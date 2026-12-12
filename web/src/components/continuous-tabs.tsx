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
    <div role="group" aria-label={label} className="flex items-center rounded-full border border-foreground/8 bg-card/80 p-0.5">
      {tabs.map((tab) => (
        <button
          key={tab.id}
          type="button"
          aria-pressed={active === tab.id}
          onClick={() => onChange(tab.id)}
          className="relative min-h-10 sm:min-h-7 rounded-full px-2.5 outline-none sm:px-3 focus-visible:ring-2 focus-visible:ring-ring"
        >
          {active === tab.id && (
            <motion.span
              layoutId={pastila}
              transition={{ type: "spring", stiffness: 380, damping: 30, mass: 0.9 }}
              className="absolute inset-0 rounded-full bg-primary shadow-[0_2px_10px_rgb(255_160_209/0.3)]"
            />
          )}
          <span
            className={cn(
              "relative font-mono text-xs font-medium transition-colors",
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
