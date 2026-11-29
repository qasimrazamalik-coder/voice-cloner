"use client";
import { useEffect, useState } from "react";
import { peekAsset, signAsset } from "./api";

/** The loadable URL for an API path (signed when the backend needs a key). Undefined while a signature is being fetched;
 *  re-signed shortly before it expires so links and players left open keep working. */
export function useAsset(path: string | null | undefined): string | undefined {
  const [url, setUrl] = useState<string | undefined>(() => (path ? peekAsset(path) : undefined));
  useEffect(() => {
    if (!path) { setUrl(undefined); return; }
    let alive = true, timer: ReturnType<typeof setTimeout> | undefined;
    setUrl(peekAsset(path));
    const run = async () => {
      const s = await signAsset(path);
      if (!alive) return;
      setUrl(s.url);
      if (s.exp) timer = setTimeout(() => void run(), Math.max(30_000, s.exp - Date.now() - 4 * 60_000));
    };
    void run();
    return () => { alive = false; clearTimeout(timer); };
  }, [path]);
  return url;
}
