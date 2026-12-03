import { Bar, BarChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'

export default function TimingChart({ data, reduce }: {data: {name: string; seconds: number}[]; reduce: boolean}) {
  return <div className={reduce ? undefined : 'chart-enter'}><ResponsiveContainer width="100%" height={195} minWidth={0}>
    <BarChart data={data} accessibilityLayer={false}>
      <XAxis dataKey="name" tick={{ fill: 'var(--muted)', fontSize: 12 }} tickLine={false} axisLine={false}/>
      <YAxis unit="s" tick={{ fill: 'var(--muted)', fontSize: 11 }} axisLine={false} tickLine={false}/>
      <Tooltip formatter={value => [value + ' s', 'Duration']} cursor={{ fill: 'var(--soft)' }}
        contentStyle={{ background: 'var(--paper)', color: 'var(--ink)', borderColor: 'var(--line)',
          borderRadius: 8, padding: '8px 12px', fontSize: '.85rem', lineHeight: 1.45 }}
        labelStyle={{ color: 'var(--ink)' }} itemStyle={{ color: 'var(--accent-ink)' }}/>
      <Bar dataKey="seconds" fill="var(--accent)" radius={[5, 5, 0, 0]} isAnimationActive={false}/>
    </BarChart>
  </ResponsiveContainer></div>
}

