"use client";

import { Eye, EyeOff } from "lucide-react";
import { useState, type ComponentProps, type ReactNode } from "react";

import { TextField } from "@/features/auth/components/text-field";

/** Password input with a show/hide toggle. */
export function PasswordField({
  label = "Password",
  error,
  hint,
  ...props
}: Omit<ComponentProps<typeof TextField>, "type" | "trailing" | "label"> & {
  label?: string;
  hint?: ReactNode;
}) {
  const [visible, setVisible] = useState(false);
  return (
    <TextField
      {...props}
      label={label}
      error={error}
      hint={hint}
      type={visible ? "text" : "password"}
      autoCapitalize="none"
      autoCorrect="off"
      spellCheck={false}
      inputClassName="pr-11"
      trailing={
        <button
          type="button"
          onClick={() => setVisible((value) => !value)}
          aria-label={visible ? "Hide password" : "Show password"}
          aria-pressed={visible}
          disabled={props.disabled}
          className="grid size-8 place-items-center rounded text-subtle-foreground transition-colors hover:text-foreground focus-visible:outline-2 focus-visible:outline-ring disabled:opacity-50"
        >
          {visible ? (
            <EyeOff aria-hidden className="size-4" />
          ) : (
            <Eye aria-hidden className="size-4" />
          )}
        </button>
      }
    />
  );
}
