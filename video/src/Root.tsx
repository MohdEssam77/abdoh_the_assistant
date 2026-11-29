import React from "react";
import { Composition } from "remotion";
import { Launch } from "./Launch";
import { TL } from "./theme";

export const Root: React.FC = () => (
  <Composition id="Launch" component={Launch} durationInFrames={TL.fps * TL.seconds} fps={TL.fps} width={1920} height={1080} />
);
