import React from "react";
import { Composition } from "remotion";
import { GridGuardCover, GridGuardDemo, TOTAL_DURATION_FRAMES } from "./GridGuardDemo";

export const RemotionRoot: React.FC = () => {
  return (
    <>
      <Composition
        id="GridGuardDemo"
        component={GridGuardDemo}
        durationInFrames={TOTAL_DURATION_FRAMES}
        fps={30}
        width={1920}
        height={1080}
      />
      <Composition
        id="GridGuardCover"
        component={GridGuardCover}
        durationInFrames={1}
        fps={30}
        width={1280}
        height={720}
      />
    </>
  );
};
