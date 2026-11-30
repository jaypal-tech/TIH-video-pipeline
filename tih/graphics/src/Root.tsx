import React from "react";
import { Composition } from "remotion";
import { Overlay, OverlayProps, calculateMetadata } from "./Overlay";

// The real props come from --props when the cut renders; these only let the composition load empty.
const empty: OverlayProps = {
  fps: 24, width: 1080, height: 1920, durationInFrames: 24,
  fonts: { serif: "Newsreader-SemiBold.ttf", italic: "Newsreader-Italic.ttf", label: "Inter-SemiBold.ttf" },
  colors: { text: "white", accent: "white", panel: "black" },
  captionSize: 66, cardLeft: 72,
  captions: [], cards: [], tags: [], timeSupers: [], title: null, trueCard: null, bug: null,
};

export const Root: React.FC = () => (
  <Composition id="Overlay" component={Overlay} durationInFrames={24} fps={24} width={1080} height={1920}
    defaultProps={empty} calculateMetadata={calculateMetadata} />
);
