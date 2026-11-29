import React from "react";
import { Img, staticFile, useCurrentFrame } from "remotion";

/* Frames recorded by tools/rec.py (public/footage/<name>/0000.jpg ...), played from frame 0 of
   the enclosing Sequence, holding the last one once they run out. */
export const FOOTAGE_FRAMES: Record<string, number> = {
  home: 135, watch: 150, board: 165, codoh: 225, memory: 60, lamps: 60,
  phone_call: 78, phone_screen: 117, phone_codoh: 135, screen_editor: 1, screen_music: 1,
};

export const footageSrc = (name: string, n: number) =>
  staticFile(`footage/${name}/${String(Math.max(0, Math.min(FOOTAGE_FRAMES[name] - 1, n))).padStart(4, "0")}.jpg`);

export const Footage: React.FC<{ name: string; offset?: number; style?: React.CSSProperties }> = ({ name, offset = 0, style }) => {
  const frame = useCurrentFrame();
  return <Img src={footageSrc(name, frame + offset)} style={{ display: "block", width: "100%", height: "100%", ...style }} />;
};
