import React from "react";
import { Composition } from "remotion";
import { Launch } from "./Launch";
import { TL } from "./theme";
import { Trailer } from "./trailer/Trailer";
import { T } from "./trailer/kit";

export const Root: React.FC = () => (
  <>
    <Composition id="Trailer" component={Trailer} durationInFrames={T.fps * T.seconds} fps={T.fps} width={1920} height={1080} />
    <Composition id="Launch" component={Launch} durationInFrames={TL.fps * TL.seconds} fps={TL.fps} width={1920} height={1080} />
  </>
);
