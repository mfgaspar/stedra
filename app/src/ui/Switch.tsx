import * as SwitchPrimitive from '@radix-ui/react-switch'
import { forwardRef, type ComponentPropsWithoutRef } from 'react'
import { cn } from '@/lib/cn'
import { useFieldControl } from './Field'

/** On/off switch (Radix Switch: role="switch", Space toggles). Wrap in <Field inline> for a label. */
export const Switch = forwardRef<HTMLButtonElement, ComponentPropsWithoutRef<typeof SwitchPrimitive.Root>>(
  function Switch({ className, ...props }, ref) {
    const field = useFieldControl(props)
    return (
      <SwitchPrimitive.Root
        ref={ref}
        className={cn(
          'relative inline-flex h-6 w-10 shrink-0 items-center rounded-control border border-control-edge bg-paper-2 transition-tone',
          "pointer-coarse:before:absolute pointer-coarse:before:-inset-y-2.5 pointer-coarse:before:-inset-x-0.5 pointer-coarse:before:content-['']",
          'data-[state=checked]:border-ink data-[state=checked]:bg-ink',
          'disabled:cursor-not-allowed disabled:opacity-60',
          className,
        )}
        {...props}
        {...field}
      >
        <SwitchPrimitive.Thumb
          className={cn(
            'block size-4 translate-x-0.5 rounded-sm bg-card transition-transform duration-150 ease-standard',
            'border border-control-edge data-[state=checked]:translate-x-[1.125rem] data-[state=checked]:border-transparent',
          )}
        />
      </SwitchPrimitive.Root>
    )
  },
)
