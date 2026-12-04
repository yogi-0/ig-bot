import React from "react";
import {AbsoluteFill, Audio, Composition, interpolate, registerRoot, staticFile, useCurrentFrame, useVideoConfig} from "remotion";

const Reel = ({title, scenes}) => {
  const frame = useCurrentFrame();
  const {durationInFrames} = useVideoConfig();
  const index = Math.min(scenes.length - 1, Math.floor(frame / (durationInFrames / scenes.length)));
  const localFrame = frame - index * (durationInFrames / scenes.length);
  const opacity = interpolate(localFrame, [0, 10], [0, 1], {extrapolateRight: "clamp"});

  return (
    <AbsoluteFill style={{background: "linear-gradient(145deg,#07152d,#193d62)", color: "white", fontFamily: "Arial, sans-serif", padding: 70, justifyContent: "center"}}>
      <Audio src={staticFile("voice.mp3")} />
      <div style={{fontSize: 34, color: "#68e5d2", letterSpacing: 4, marginBottom: 45}}>TECH EXPLAINED</div>
      <div style={{fontSize: 68, fontWeight: 800, lineHeight: 1.15, marginBottom: 55, overflowWrap: "anywhere"}}>{title}</div>
      <div style={{opacity, borderLeft: "8px solid #68e5d2", paddingLeft: 28, fontSize: 45, lineHeight: 1.35, overflowWrap: "anywhere"}}>{scenes[index]}</div>
      <div style={{position: "absolute", bottom: 90, left: 70, right: 70, height: 7, background: "#ffffff33"}}>
        <div style={{width: `${(frame / durationInFrames) * 100}%`, height: "100%", background: "#68e5d2"}} />
      </div>
    </AbsoluteFill>
  );
};

const Root = () => (
  <Composition
    id="Explainer"
    component={Reel}
    width={720}
    height={1280}
    fps={30}
    durationInFrames={300}
    defaultProps={{title: "Tech explained", scenes: ["A short example."], durationFrames: 300}}
    calculateMetadata={({props}) => ({durationInFrames: props.durationFrames})}
  />
);

registerRoot(Root);
