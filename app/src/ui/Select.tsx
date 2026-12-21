import * as SelectPrimitive from '@radix-ui/react-select'
import { CheckIcon, ChevronDownIcon, ChevronUpIcon } from '@radix-ui/react-icons'
import { forwardRef, type ComponentPropsWithoutRef, type ReactNode } from 'react'
import { cn } from '@/lib/cn'
import { controlVariants } from './Input'
import { useFieldControl } from './Field'

/**
 * Compound select on Radix Select (listbox, typeahead and keyboard handled by Radix).
 *
 *   <Select value={v} onValueChange={setV}>
 *     <SelectTrigger placeholder="Choose…" />
 *     <SelectContent>
 *       <SelectItem value="auto">auto</SelectItem>
 *     </SelectContent>
 *   </Select>
 */
export const Select = SelectPrimitive.Root
export const SelectGroup = SelectPrimitive.Group

export interface SelectTriggerProps extends ComponentPropsWithoutRef<typeof SelectPrimitive.Trigger> {
  placeholder?: ReactNode
  density?: 'default' | 'compact'
}

export const SelectTrigger = forwardRef<HTMLButtonElement, SelectTriggerProps>(function SelectTrigger(
  { className, placeholder, children, density = 'default', ...props },
  ref,
) {
  const field = useFieldControl(props)
  return (
    <SelectPrimitive.Trigger
      ref={ref}
      className={cn(
        controlVariants(),
        'inline-flex items-center justify-between gap-2 text-left data-[placeholder]:text-muted',
        density === 'compact'
          ? 'min-h-8 px-2 py-1 text-xs pointer-coarse:min-h-11'
          : 'min-h-11',
        className,
      )}
      {...props}
      {...field}
    >
      {children ?? <SelectPrimitive.Value placeholder={placeholder} />}
      <SelectPrimitive.Icon asChild>
        <ChevronDownIcon className="size-4 shrink-0 text-muted" />
      </SelectPrimitive.Icon>
    </SelectPrimitive.Trigger>
  )
})

export const SelectValue = SelectPrimitive.Value

export const SelectContent = forwardRef<
  HTMLDivElement,
  ComponentPropsWithoutRef<typeof SelectPrimitive.Content>
>(function SelectContent({ className, children, position = 'popper', sideOffset = 4, ...props }, ref) {
  return (
    <SelectPrimitive.Portal>
      <SelectPrimitive.Content
        ref={ref}
        position={position}
        sideOffset={sideOffset}
        className={cn(
          'z-50 max-h-[min(var(--radix-select-content-available-height),20rem)] min-w-[var(--radix-select-trigger-width)]',
          'overflow-hidden rounded-control border border-control-edge bg-card text-ink',
          className,
        )}
        {...props}
      >
        <SelectPrimitive.ScrollUpButton className="flex h-6 items-center justify-center text-muted">
          <ChevronUpIcon />
        </SelectPrimitive.ScrollUpButton>
        <SelectPrimitive.Viewport className="p-1">{children}</SelectPrimitive.Viewport>
        <SelectPrimitive.ScrollDownButton className="flex h-6 items-center justify-center text-muted">
          <ChevronDownIcon />
        </SelectPrimitive.ScrollDownButton>
      </SelectPrimitive.Content>
    </SelectPrimitive.Portal>
  )
})

export const SelectItem = forwardRef<HTMLDivElement, ComponentPropsWithoutRef<typeof SelectPrimitive.Item>>(
  function SelectItem({ className, children, ...props }, ref) {
    return (
      <SelectPrimitive.Item
        ref={ref}
        className={cn(
          'relative flex min-h-9 cursor-default items-center rounded-sm py-2 pr-8 pl-3 font-mono text-sm outline-none select-none',
          'data-[highlighted]:bg-paper-2 data-[disabled]:pointer-events-none data-[disabled]:text-muted',
          className,
        )}
        {...props}
      >
        <SelectPrimitive.ItemText>{children}</SelectPrimitive.ItemText>
        <SelectPrimitive.ItemIndicator className="absolute right-2 inline-flex items-center">
          <CheckIcon className="size-4" />
        </SelectPrimitive.ItemIndicator>
      </SelectPrimitive.Item>
    )
  },
)

/** Must sit inside a SelectGroup (Radix requirement). */
export const SelectLabel = forwardRef<HTMLDivElement, ComponentPropsWithoutRef<typeof SelectPrimitive.Label>>(
  function SelectLabel({ className, ...props }, ref) {
    return (
      <SelectPrimitive.Label
        ref={ref}
        className={cn('px-3 pt-2 pb-1 font-mono text-caption font-semibold tracking-wider text-muted uppercase', className)}
        {...props}
      />
    )
  },
)

export const SelectSeparator = forwardRef<
  HTMLDivElement,
  ComponentPropsWithoutRef<typeof SelectPrimitive.Separator>
>(function SelectSeparator({ className, ...props }, ref) {
  return <SelectPrimitive.Separator ref={ref} className={cn('my-1 h-px bg-line', className)} {...props} />
})
