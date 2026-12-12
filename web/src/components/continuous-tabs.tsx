"use client";

// Pornit din „Continuous Tabs”, Watermelon UI (MIT): culori din temă și stare controlată din exterior.
import { useId } from "react";
import { motion } from "motion/react";
import { cn } from "@/lib/utils";

type Tab = { id: string; label: string };

export function ContinuousTabs({
  tabs,
  active,
  onChange,
  label,
}: {
  tabs: Tab[];
  active: string;
  onChange: (id: string) => void;
  label: string;
}) {
  const pastila = useId();
  return (
    <div role="group" aria-label={label} className="flex items-center rounded-full border bg-card p-1">
      {tabs.map((tab) => (
        <button
          key={tab.id}
          type="button"
          aria-pressed={active === tab.id}
          onClick={() => onChange(tab.id)}
          className="relative min-h-9 rounded-full px-3 outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          {active === tab.id && (
            <motion.span
              layoutId={pastila}
              transition={{ type: "spring", stiffness: 380, damping: 30, mass: 0.9 }}
              className="absolute inset-0 rounded-full bg-primary"
            />
          )}
          <span
            className={cn(
              "relative font-mono text-sm font-medium transition-colors",
              active === tab.id ? "text-primary-foreground" : "text-muted-foreground",
            )}
          >
            {tab.label}
          </span>
        </button>
      ))}
    </div>
  );
}
