"use client";

import React from "react";
import { motion } from "framer-motion";

interface AudioWaveformProps {
  level: number; // 0..1
  active: boolean;
  bars?: number;
  tone?: "sky" | "emerald" | "violet";
  reducedMotion?: boolean;
}

const TONE_CLASS: Record<NonNullable<AudioWaveformProps["tone"]>, string> = {
  sky: "bg-sky-400",
  emerald: "bg-emerald-400",
  violet: "bg-violet-400",
};

export function AudioWaveform({
  level,
  active,
  bars = 5,
  tone = "sky",
  reducedMotion = false,
}: AudioWaveformProps) {
  const safeLevel = Math.min(1, Math.max(0.08, level));

  return (
    <div className="flex items-center gap-[3px] h-5" aria-hidden="true">
      {Array.from({ length: bars }).map((_, idx) => {
        const centerDist = Math.abs(idx - (bars - 1) / 2);
        const weight = 1 - centerDist * 0.18;
        const heightPx = active
          ? Math.round(5 + 15 * safeLevel * weight)
          : 4;

        if (reducedMotion) {
          return (
            <span
              key={idx}
              className={`w-[3px] rounded-full transition-[height] duration-150 ${TONE_CLASS[tone]}`}
              style={{ height: `${heightPx}px`, opacity: active ? 0.95 : 0.35 }}
            />
          );
        }

        return (
          <motion.span
            key={idx}
            className={`w-[3px] rounded-full ${TONE_CLASS[tone]}`}
            animate={
              active
                ? {
                    height: [
                      Math.max(4, heightPx * 0.55),
                      Math.min(20, heightPx * 1.15),
                      Math.max(5, heightPx * 0.7),
                    ],
                    opacity: 0.95,
                  }
                : { height: 4, opacity: 0.35 }
            }
            transition={{
              duration: 0.6 + idx * 0.08,
              repeat: active ? Infinity : 0,
              ease: "easeInOut",
            }}
          />
        );
      })}
    </div>
  );
}
