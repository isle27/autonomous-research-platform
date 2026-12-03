import * as Select from '@radix-ui/react-select'
import { Check, ChevronDown } from 'lucide-react'
import { useId } from 'react'

type Option<Value extends string> = { value: Value; label: string }

export function SelectField<Value extends string>({ label, value, options, onChange, labelHidden = false }: {
  label: string
  value: Value
  options: readonly Option<Value>[]
  onChange: (value: Value) => void
  labelHidden?: boolean
}) {
  const id = useId()
  const selected = 'value:' + value
  return <div className="select-field">
    <label htmlFor={id} className={labelHidden ? 'sr-only' : undefined}>{label}</label>
    <Select.Root value={selected} onValueChange={encoded => {
      const option = options.find(item => 'value:' + item.value === encoded)
      if (option) onChange(option.value)
    }}>
      <Select.Trigger className="select-trigger" id={id}>
        <Select.Value/>
        <Select.Icon asChild><ChevronDown size={15}/></Select.Icon>
      </Select.Trigger>
      <Select.Portal>
        <Select.Content className="select-menu" position="popper" sideOffset={6} collisionPadding={12}>
          <Select.Viewport>
            {options.map(option => <Select.Item key={option.value} className="select-option" value={'value:' + option.value}>
              <Select.ItemText>{option.label}</Select.ItemText>
              <Select.ItemIndicator className="select-indicator"><Check size={15}/></Select.ItemIndicator>
            </Select.Item>)}
          </Select.Viewport>
        </Select.Content>
      </Select.Portal>
    </Select.Root>
  </div>
}

