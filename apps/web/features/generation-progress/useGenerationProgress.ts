"use client";

import { useEffect, useRef, useState } from "react";
import { API_BASE, apiHeaders, productApi } from "@/shared/api/client";
import type { GenerationJob, ProgressEvent } from "@/shared/api/types";

const terminal = new Set(["succeeded", "failed", "canceled"]);

export function useGenerationProgress(jobId: string | null) {
  const [job, setJob] = useState<GenerationJob | null>(null);
  const [events, setEvents] = useState<ProgressEvent[]>([]);
  const [connection, setConnection] = useState<"idle" | "connecting" | "live" | "retrying">("idle");
  const lastSequence = useRef(0);

  useEffect(() => {
    setJob(null);
    setEvents([]);
    lastSequence.current = 0;
    if (!jobId) return;
    const activeJobId = jobId;
    const controller = new AbortController();
    let stopped = false;

    function append(event: ProgressEvent) {
      if (event.sequence <= lastSequence.current) return;
      lastSequence.current = event.sequence;
      setEvents((current) => [...current, event].slice(-80));
    }

    async function consume() {
      let retryDelay = 500;
      while (!stopped) {
        try {
          setConnection(lastSequence.current ? "retrying" : "connecting");
          const snapshot = await productApi.getGenerationJob(activeJobId);
          setJob(snapshot);
          if (terminal.has(snapshot.status)) return;
          const response = await fetch(`${API_BASE}/v1/generation-jobs/${activeJobId}/events`, {
            headers: apiHeaders({
              Accept: "text/event-stream",
              ...(lastSequence.current ? { "Last-Event-ID": String(lastSequence.current) } : {}),
            }),
            signal: controller.signal,
            cache: "no-store",
          });
          if (!response.ok || !response.body) throw new Error(`Progress stream ${response.status}`);
          setConnection("live");
          const reader = response.body.getReader();
          const decoder = new TextDecoder();
          let buffer = "";
          while (!stopped) {
            const { done, value } = await reader.read();
            buffer += decoder.decode(value || new Uint8Array(), { stream: !done });
            const frames = buffer.split("\n\n");
            buffer = frames.pop() || "";
            for (const frame of frames) {
              const data = frame.split("\n").find((line) => line.startsWith("data: "));
              if (!data) continue;
              append(JSON.parse(data.slice(6)) as ProgressEvent);
            }
            if (done) break;
          }
          const finalSnapshot = await productApi.getGenerationJob(activeJobId);
          setJob(finalSnapshot);
          if (terminal.has(finalSnapshot.status)) return;
          retryDelay = 500;
        } catch (error) {
          if (stopped || (error instanceof DOMException && error.name === "AbortError")) return;
          setConnection("retrying");
          await new Promise((resolve) => window.setTimeout(resolve, retryDelay));
          retryDelay = Math.min(retryDelay * 2, 5000);
        }
      }
    }

    void consume();
    return () => {
      stopped = true;
      controller.abort();
      setConnection("idle");
    };
  }, [jobId]);

  const newest = events.at(-1);
  return {
    job: newest && job ? { ...job, stage: newest.stage, percent: newest.percent } : job,
    events,
    connection,
  };
}
