import React from "react";
import {AbsoluteFill, Audio, Composition, interpolate, registerRoot, staticFile, useCurrentFrame, useVideoConfig} from "remotion";

const Reel = ({title, scenes, sceneTimings = []}) => {
  const frame = useCurrentFrame();
  const {durationInFrames} = useVideoConfig();
  const timings = sceneTimings.length === scenes.length
    ? sceneTimings
    : scenes.map((_, index) => ({
        startFrame: Math.floor(index * durationInFrames / scenes.length),
        endFrame: Math.floor((index + 1) * durationInFrames / scenes.length),
      }));
  const foundIndex = timings.findIndex((item) => frame < item.endFrame);
  const index = foundIndex === -1 ? scenes.length - 1 : Math.max(0, foundIndex);
  const localFrame = frame - timings[index].startFrame;
  const opacity = interpolate(localFrame, [0, 8], [0, 1], {extrapolateRight: "clamp"});
  const sceneProgress = Math.max(0, Math.min(1,
    (frame - timings[index].startFrame) /
    Math.max(1, timings[index].endFrame - timings[index].startFrame)));

  return (
    <AbsoluteFill style={{background: "linear-gradient(145deg,#07152d,#193d62)", color: "white", fontFamily: "Arial, sans-serif", padding: 64, justifyContent: "center"}}>
      <Audio src={staticFile("voice.mp3")} />
      <div style={{fontSize: 28, color: "#68e5d2", letterSpacing: 4, marginBottom: 42}}>IDEAS IN A MINUTE</div>
      <div style={{fontSize: 62, fontWeight: 800, lineHeight: 1.12, marginBottom: 62, overflowWrap: "anywhere"}}>{title}</div>
      <div style={{background: "#ffffff12", border: "2px solid #68e5d288", borderRadius: 28, padding: 34, boxShadow: "0 18px 55px #00000055"}}>
        <div style={{fontSize: 20, color: "#68e5d2", fontWeight: 700, marginBottom: 18}}>KEY POINT {index + 1} / {scenes.length}</div>
        <div style={{opacity, fontSize: 43, fontWeight: 700, lineHeight: 1.3, overflowWrap: "anywhere"}}>{scenes[index]}</div>
      </div>
      <div style={{position: "absolute", bottom: 88, left: 64, right: 64, height: 8, background: "#ffffff33", borderRadius: 8, overflow: "hidden"}}>
        <div style={{width: \`\${(frame / durationInFrames) * 100}%\`, height: "100%", background: "#68e5d2"}} />
      </div>
      <div style={{position: "absolute", bottom: 112, left: 64, right: 64, height: 4, background: "#ffffff22", borderRadius: 4}}>
        <div style={{width: \`\${sceneProgress * 100}%\`, height: "100%", background: "#ffffffcc", borderRadius: 4}} />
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
