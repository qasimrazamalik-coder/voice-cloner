"use client";
import { AnchorHTMLAttributes, AudioHTMLAttributes } from "react";
import { useAsset } from "@/lib/useAsset";
import { useT } from "@/lib/i18n";

/** A link to an API file (download). `path` is the API path; the href is filled in once it is signed. */
export function AssetLink({ path, ...a }: Omit<AnchorHTMLAttributes<HTMLAnchorElement>, "href"> & { path: string }) {
  const href = useAsset(path);
  return <a {...a} href={href} aria-disabled={href ? undefined : true} />;
}

/** An audio player for an API file. */
export function AssetAudio({ path, ...a }: Omit<AudioHTMLAttributes<HTMLAudioElement>, "src"> & { path: string }) {
  const src = useAsset(path);
  return <audio {...a} src={src} />;
}

/** Small print next to download/export buttons: what comes out of here is AI-generated and labelled as such. */
export function AiNotice({ className = "" }: { className?: string }) {
  const { t } = useT();
  return <p data-testid="ai-notice" className={`text-xs text-mute ${className}`}>{t.common.aiNotice}</p>;
}
