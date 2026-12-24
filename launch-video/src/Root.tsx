import React from "react";
import { Composition, Still } from "remotion";
import { CodohLaunch } from "./CodohLaunch";
import { CodohPoster } from "./CodohPoster";
import { FPS, HEIGHT, TOTAL_FRAMES, WIDTH } from "./theme";

export const RemotionRoot: React.FC = () => (
  <>
    {/* Primary 1080p 30fps composition — ideal for LinkedIn, X, and YouTube */}
    <Composition
      id="CodohLaunch"
      component={CodohLaunch}
      durationInFrames={TOTAL_FRAMES / 2}
      fps={30}
      width={WIDTH}
      height={HEIGHT}
    />
    {/* Optional 60fps high-frame-rate composition */}
    <Composition
      id="CodohLaunch60"
      component={CodohLaunch}
      durationInFrames={TOTAL_FRAMES}
      fps={FPS}
      width={WIDTH}
      height={HEIGHT}
    />
    <Still
      id="CodohPoster"
      component={CodohPoster}
      width={WIDTH}
      height={HEIGHT}
    />
  </>
);
