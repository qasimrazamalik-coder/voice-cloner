import { Page } from "@playwright/test";

/** A valid 1-second 16-bit mono WAV (220 Hz tone), enough for the stub API to accept as a reference clip. */
export function wavBytes(seconds = 8, sr = 24000): Buffer {
  const n = sr * seconds, data = Buffer.alloc(n * 2);
  for (let i = 0; i < n; i++) data.writeInt16LE(Math.round(Math.sin((2 * Math.PI * 220 * i) / sr) * 9000), i * 2);
  const h = Buffer.alloc(44);
  h.write("RIFF", 0); h.writeUInt32LE(36 + data.length, 4); h.write("WAVEfmt ", 8); h.writeUInt32LE(16, 16); h.writeUInt16LE(1, 20); h.writeUInt16LE(1, 22);
  h.writeUInt32LE(sr, 24); h.writeUInt32LE(sr * 2, 28); h.writeUInt16LE(2, 32); h.writeUInt16LE(16, 34); h.write("data", 36); h.writeUInt32LE(data.length, 40);
  return Buffer.concat([h, data]);
}

/** The consent checkbox every voice-creating form shows (English label). */
export const CONSENT = /I own this voice or have the speaker’s clear permission/;

/** Creates a voice through the Voices page. Safe to call again: the API replaces a voice with the same name. */
export async function createVoice(page: Page, name = "e2e-voice") {
  await page.goto("/voices");
  await page.getByLabel("Name", { exact: true }).fill(name);
  await page.locator('input[type="file"]').first().setInputFiles({ name: "ref.wav", mimeType: "audio/wav", buffer: wavBytes() });
  await page.getByRole("checkbox", { name: CONSENT }).first().check();
  await page.getByRole("button", { name: "Save voice" }).click();
  await page.getByText(/saved|✅/i).first().waitFor();
  return name;
}
