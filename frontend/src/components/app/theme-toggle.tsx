"use client";
import { say } from "@/lib/say";
import { Monitor, Moon, Sun } from "lucide-react";
import { IconButton } from "@/components/ui/basic";
import { usePrefs, type Theme } from "@/lib/hooks";

const NEXT: Record<Theme, Theme> = { dark: "light", light: "system", system: "dark" };
export function ThemeToggle() {
  const { theme, setTheme } = usePrefs();
  const Icon = { dark: Moon, light: Sun, system: Monitor }[theme];
  return (
    <IconButton label={say("theme-toggle.appearance", theme === "system" ? say("theme-toggle.same-as-this-device") : theme)} data-testid="theme-toggle" onClick={() => setTheme(NEXT[theme])}>
      <Icon className="size-4" />
    </IconButton>
  );
}
