'use client';

import React, { createContext, useCallback, useContext, useRef, useState } from 'react';
import { Database, RefreshCw } from 'lucide-react';
import { MIN_VIEW_TRANSITION_MS, computeRemainingTransitionDelay } from '../lib/view-transition';

interface ViewTransitionContextValue {
  isTransitioning: boolean;
  transitionLabel: string;
  startViewTransition: (label: string, work?: () => Promise<unknown> | void) => Promise<void>;
  trackActiveViewLoad: <T>(promise: Promise<T>) => Promise<T>;
}

const ViewTransitionContext = createContext<ViewTransitionContextValue>({
  isTransitioning: false,
  transitionLabel: '',
  startViewTransition: async (_label, work) => {
    if (work) await work();
  },
  trackActiveViewLoad: (promise) => promise,
});

export function useViewTransition(): ViewTransitionContextValue {
  return useContext(ViewTransitionContext);
}

function waitMs(ms: number): Promise<void> {
  return new Promise((resolve) => {
    window.setTimeout(resolve, ms);
  });
}

export function ViewTransitionProvider({ children }: { children: React.ReactNode }) {
  const [isTransitioning, setIsTransitioning] = useState(false);
  const [transitionLabel, setTransitionLabel] = useState('');

  const seqRef = useRef(0);
  const pendingLoadsRef = useRef<Set<Promise<unknown>>>(new Set());

  const trackActiveViewLoad = useCallback(<T,>(promise: Promise<T>): Promise<T> => {
    if (seqRef.current > 0) {
      const guarded = promise.then(
        () => undefined,
        () => undefined
      );
      pendingLoadsRef.current.add(guarded);
      guarded.finally(() => {
        pendingLoadsRef.current.delete(guarded);
      });
    }
    return promise;
  }, []);

  const startViewTransition = useCallback(
    async (label: string, work?: () => Promise<unknown> | void) => {
      const mySeq = seqRef.current + 1;
      seqRef.current = mySeq;
      pendingLoadsRef.current.clear();

      setTransitionLabel(label);
      setIsTransitioning(true);

      const startedAt = typeof performance !== 'undefined' ? performance.now() : Date.now();
      try {
        if (work) {
          await work();
        }
        // Allow newly mounted view effects one micro-tick to register their fetch promises
        await waitMs(16);
        while (pendingLoadsRef.current.size > 0 && seqRef.current === mySeq) {
          const snapshot = Array.from(pendingLoadsRef.current);
          await Promise.allSettled(snapshot);
        }
      } finally {
        const endedAt = typeof performance !== 'undefined' ? performance.now() : Date.now();
        const remaining = computeRemainingTransitionDelay(
          endedAt - startedAt,
          MIN_VIEW_TRANSITION_MS
        );
        if (remaining > 0 && seqRef.current === mySeq) {
          await waitMs(remaining);
        }
        if (seqRef.current === mySeq) {
          seqRef.current = 0;
          setIsTransitioning(false);
          setTransitionLabel('');
        }
      }
    },
    []
  );

  return (
    <ViewTransitionContext.Provider
      value={{
        isTransitioning,
        transitionLabel,
        startViewTransition,
        trackActiveViewLoad,
      }}
    >
      {children}

      {isTransitioning && (
        <div
          role="status"
          aria-live="polite"
          aria-busy="true"
          className="fixed inset-0 z-50 bg-canvas/90 flex items-center justify-center p-4 transition-opacity duration-150"
        >
          <div className="bg-surface border border-line rounded-2xl px-7 py-6 max-w-xs w-full flex flex-col items-center text-center gap-3.5">
            <div className="relative flex items-center justify-center">
              <div
                data-solid-btn="true"
                className="w-11 h-11 rounded-xl btn-primary flex items-center justify-center"
              >
                <Database className="w-5 h-5" />
              </div>
              <span className="absolute -bottom-1 -right-1 w-5 h-5 rounded-full bg-surface border border-line flex items-center justify-center">
                <RefreshCw className="w-3 h-3 text-brand animate-spin" />
              </span>
            </div>

            <div className="space-y-1">
              <div className="text-sm font-bold text-ink">
                {transitionLabel ? `Đang mở ${transitionLabel}…` : 'Đang chuyển giao diện…'}
              </div>
              <div className="text-xs text-muted">
                Đang đồng bộ dữ liệu giao diện SQLArena…
              </div>
            </div>

            <div className="w-full h-1.5 rounded-full bg-soft overflow-hidden border border-line">
              <div className="h-full w-2/3 rounded-full bg-brand" />
            </div>
          </div>
        </div>
      )}
    </ViewTransitionContext.Provider>
  );
}
