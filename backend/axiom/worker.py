import logging
import signal
from threading import Event

from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.types import Command
from sqlalchemy import func, select, update

from . import openrouter, quota
from .config import settings
from .db import artifacts, checkpoint_connection, engine, event, projects, put_artifact, events
from .workflow import Runtime, WorkflowControl, build_graph

LOGGER = logging.getLogger("axiom.worker")
WORKER_LOCK = 721479620121317


class WorkerStopping(Exception):
    pass


def transition(conn, project_id, status, **changes):
    conn.execute(update(projects).where(projects.c.id == project_id).values(
        status=status, updated_at=func.now(), **changes))
    event(conn, project_id, "workflow", status=status)


def claim():
    with engine().begin() as conn:
        project = conn.execute(select(projects).where(projects.c.status.in_(["queued", "running"]))
                               .order_by(projects.c.updated_at).limit(1).with_for_update(skip_locked=True)).mappings().first()
        if project:
            if project["status"] == "running":
                event(conn, project["id"], "recovery", reason="Worker restarted before completion")
            transition(conn, project["id"], "running")
        return project


def pending_interrupt(snapshot):
    return any(task.interrupts for task in snapshot.tasks)


def release_interrupted_attempt(conn, project_id, checkpoint_id):
    # An attempt belongs to the checkpoint preceding its graph step. If that
    # checkpoint is still current, the step can replay. Daily usage stays charged.
    last = conn.execute(select(events.c.kind, events.c.data).where(
        events.c.project_id == project_id,
        events.c.kind.in_(("model_reserved", "model_released")),
        events.c.data["attempt_checkpoint"].as_string() == checkpoint_id,
    ).order_by(events.c.id.desc()).limit(1)).first()
    if last is not None and last.kind == "model_reserved":
        event(conn, project_id, "model_released", name=last.data["name"], provider=openrouter.PROVIDER,
              attempt_checkpoint=checkpoint_id, reason="Interrupted before the workflow checkpoint advanced")


def execute(project, saver, stop=None):
    project_id = project["id"]
    recovering = project["status"] == "running"
    checkpoint_id = ""

    def record(kind, **data):
        if kind == "model_released":
            data["attempt_checkpoint"] = checkpoint_id
        with engine().begin() as conn:
            event(conn, project_id, kind, **data)

    def save(kind, data):
        with engine().begin() as conn:
            put_artifact(conn, project_id, kind, data)

    def load(kind):
        with engine().connect() as conn:
            return conn.scalar(select(artifacts.c.data).where(
                artifacts.c.project_id == project_id, artifacts.c.kind == kind))

    def reserve(stage, limit):
        with engine().begin() as conn:
            calls, released = conn.execute(select(
                func.count().filter(events.c.kind == "model_reserved"),
                func.count().filter(events.c.kind == "model_released"),
            ).where(events.c.project_id == project_id, events.c.data["provider"].as_string() == openrouter.PROVIDER)).one()
            if calls - released >= limit:
                raise ValueError("Model call budget exhausted")
            quota.reserve(conn, settings(), project["user_id"])
            event(conn, project_id, "model_reserved", name=stage, provider=openrouter.PROVIDER,
                  attempt_checkpoint=checkpoint_id)

    def control():
        if stop is not None and stop.is_set():
            raise WorkerStopping
        with engine().connect() as conn:
            directive = conn.scalar(select(projects.c.directive).where(projects.c.id == project_id))
        if directive in {"pause", "cancel"}:
            raise WorkflowControl

    graph = build_graph(saver, Runtime(settings(), record, save, reserve, load, control), stepwise=True)
    config = {"configurable": {"thread_id": project_id}, "recursion_limit": 30}
    for _ in range(32):
        if stop is not None and stop.is_set():
            return
        snapshot = graph.get_state(config)
        checkpoint_id = snapshot.config["configurable"].get("checkpoint_id", "")
        with engine().begin() as conn:
            current = conn.execute(select(projects).where(projects.c.id == project_id)
                                   .with_for_update()).mappings().one()
            if current["directive"] == "cancel":
                transition(conn, project_id, "cancelled", directive=None)
                return
            if snapshot.values and not snapshot.next:
                # A checkpoint can contain only input after an interrupted initial write.
                if "report" in snapshot.values or snapshot.values.get("approved") is False:
                    status = "completed" if "report" in snapshot.values else "rejected"
                    transition(conn, project_id, status, directive=None)
                    return
            if current["directive"] == "pause":
                transition(conn, project_id, "paused", directive=None)
                return
            decision = current["decision"]
            if pending_interrupt(snapshot) and decision is None:
                transition(conn, project_id, "awaiting_approval")
                return
            if recovering:
                release_interrupted_attempt(conn, project_id, checkpoint_id)
                recovering = False

        if pending_interrupt(snapshot):
            payload = Command(resume=decision)
        elif snapshot.next:
            payload = None
        else:
            payload = project["input"]
        try:
            graph.invoke(payload, config, durability="sync")
        except openrouter.InferencePaused as error:
            with engine().begin() as conn:
                directive = conn.scalar(select(projects.c.directive).where(projects.c.id == project_id).with_for_update())
                expires = quota.cooldown_until(conn, error.retry_after) if error.retry_after else None
                if directive == "cancel":
                    transition(conn, project_id, "cancelled", directive=None)
                else:
                    transition(conn, project_id, "paused", directive=None)
                    reason = str(error) + (f" Retry after {quota.timestamp(expires)} UTC." if expires else "")
                    event(conn, project_id, "inference_paused", provider=openrouter.PROVIDER, reason=reason)
            return
        except WorkflowControl:
            continue
    raise RuntimeError("Workflow step limit reached")


def run(stop, poll_seconds=1.5):
    while not stop.is_set():
        try:
            # A dedicated direct connection owns the worker lock and checkpoint writes.
            with checkpoint_connection() as checkpoint:
                if not checkpoint.execute("SELECT pg_try_advisory_lock(%s) AS locked",
                                          (WORKER_LOCK,)).fetchone()["locked"]:
                    stop.wait(4)
                    continue
                saver = PostgresSaver(checkpoint)
                while not stop.is_set():
                    checkpoint.execute("SELECT 1")
                    project = claim()
                    if not project:
                        stop.wait(poll_seconds)
                        continue
                    try:
                        execute(project, saver, stop)
                    except WorkerStopping:
                        return
                    except Exception as error:
                        LOGGER.error("Project %s failed (%s)", project["id"], type(error).__name__)
                        if checkpoint.closed or checkpoint.broken:
                            raise
                        with engine().begin() as conn:
                            current = conn.execute(select(projects).where(projects.c.id == project["id"])
                                                   .with_for_update()).mappings().one()
                            status = "cancelled" if current["directive"] == "cancel" else "failed"
                            transition(conn, project["id"], status, directive=None,
                                       failures=current["failures"] + 1)
                            event(conn, project["id"], "failure", error=type(error).__name__)
        except Exception as error:
            LOGGER.error("Worker storage unavailable (%s); reconnecting", type(error).__name__)
            stop.wait(4)


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    settings().require_storage()
    stop = Event()
    for signum in (signal.SIGINT, signal.SIGTERM):
        signal.signal(signum, lambda *_: stop.set())
    run(stop)


if __name__ == "__main__":
    main()

