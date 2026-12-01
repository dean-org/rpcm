'use client';

import { useCallback, useRef, useState } from 'react';

/**
 * Run one step at a time until there is nothing left, or until asked to stop.
 *
 * The ProGres pass and the submission pass are both sequential by requirement,
 * and this is what makes that visible: the screen calls the API with a limit of
 * ONE household, redraws, and goes round again. An officer watches the list
 * fill in, can stop it, and can carry on later - the API is resumable because
 * it only ever asks about households that have no answer yet.
 *
 * `step` returns how many are still left to do. Returning 0 ends the run.
 */
export function useSequentialRun() {
    const [running, setRunning] = useState(false);
    const [done, setDone] = useState(0);
    const stopRef = useRef(false);

    const stop = useCallback(() => {
        stopRef.current = true;
    }, []);

    const run = useCallback(
        async (step: () => Promise<number>, maxSteps = 5000) => {
            stopRef.current = false;
            setRunning(true);
            setDone(0);
            try {
                for (let i = 0; i < maxSteps; i += 1) {
                    if (stopRef.current) break;
                    const remaining = await step();
                    setDone((count) => count + 1);
                    if (remaining <= 0) break;
                }
            } finally {
                setRunning(false);
                stopRef.current = false;
            }
        },
        [],
    );

    return { run, stop, running, done };
}
