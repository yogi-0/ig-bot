import React from "react";
import {
  AbsoluteFill, Audio, Composition, Img, interpolate, registerRoot,
  staticFile, useCurrentFrame, useVideoConfig,
} from "remotion";

const Reel = ({title, scenes, sceneImages = [], sceneTimings = []}) => {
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
  const localFrame = Math.max(0, frame - timings[index].startFrame);
  const sceneDuration = Math.max(1, timings[index].endFrame - timings[index].startFrame);
  const sceneProgress = Math.max(0, Math.min(1, localFrame / sceneDuration));
  const zoom = interpolate(localFrame, [0, sceneDuration], [1.04, 1.17], {
    extrapolateLeft: "clamp", extrapolateRight: "clamp",
  });
  const drift = interpolate(localFrame, [0, sceneDuration], [index % 2 ? 13 : -13, index % 2 ? -13 : 13], {
    extrapolateLeft: "clamp", extrapolateRight: "clamp",
  });
  const enterOpacity = interpolate(localFrame, [0, 10], [0, 1], {extrapolateRight: "clamp"});

  return (
    <AbsoluteFill style={{backgroundColor: "#050914", color: "white", fontFamily: '"Noto Sans Devanagari", "Noto Sans", Arial, sans-serif'}}>
      <Audio src={staticFile("voice.mp3")} />
      {sceneImages[index] ? (
        <Img
          src={staticFile(sceneImages[index])}
          style={{
            position: "absolute", width: "100%", height: "100%",
            objectFit: "cover", transform: `scale(${zoom}) translateX(${drift}px)`,
            filter: "saturate(1.12) contrast(1.04)",
          }}
        />
      ) : (
        <AbsoluteFill style={{background: "radial-gradient(circle at 50% 35%, #25466b, #050914 72%)"}} />
      )}
      <AbsoluteFill style={{
        background: "linear-gradient(180deg, rgba(3,8,18,.72) 0%, rgba(3,8,18,.04) 30%, rgba(3,8,18,.18) 48%, rgba(3,8,18,.92) 100%)",
      }} />
      <div style={{
        position: "absolute", top: 62, left: 48, right: 48,
        display: "flex", justifyContent: "space-between", alignItems: "center",
      }}>
        <div style={{
          color: "#9ff7e8", fontSize: 20, fontWeight: 800, letterSpacing: 3,
          textTransform: "uppercase", textShadow: "0 2px 16px #000",
        }}>IDEAS IN A MINUTE</div>
        <div style={{
          padding: "10px 16px", borderRadius: 30, border: "1px solid #ffffff66",
          background: "#07111dcc", color: "white", fontSize: 17, fontWeight: 700,
          letterSpacing: 1,
        }}>EXPLAINED</div>
      </div>
      <div style={{
        position: "absolute", top: 132, left: 48, right: 48,
        color: "white", fontSize: 38, lineHeight: 1.12, fontWeight: 800,
        textShadow: "0 3px 22px #000", opacity: enterOpacity,
      }}>{title}</div>
      <div style={{
        position: "absolute", left: 38, right: 38, bottom: 94,
        padding: "30px 30px 28px", borderRadius: 25,
        background: "linear-gradient(135deg, rgba(5,14,29,.91), rgba(9,25,43,.82))",
        border: "1px solid rgba(159,247,232,.45)",
        boxShadow: "0 18px 55px rgba(0,0,0,.42)",
        opacity: enterOpacity,
      }}>
        <div style={{
          display: "flex", justifyContent: "space-between", alignItems: "center",
          marginBottom: 17,
        }}>
          <div style={{fontSize: 18, fontWeight: 800, letterSpacing: 2, color: "#9ff7e8"}}>
            KEY IDEA {String(index + 1).padStart(2, "0")}
          </div>
          <div style={{fontSize: 17, color: "#ffffffbb", fontWeight: 700}}>
            {index + 1} / {scenes.length}
          </div>
        </div>
        <div style={{
          fontSize: 36, fontWeight: 750, lineHeight: 1.25,
          overflowWrap: "anywhere", textShadow: "0 2px 12px #0008",
        }}>{scenes[index]}</div>
      </div>
      <div style={{
        position: "absolute", bottom: 48, left: 48, right: 48,
        height: 6, background: "#ffffff55", borderRadius: 10, overflow: "hidden",
      }}>
        <div style={{
          width: `${((frame + 1) / durationInFrames) * 100}%`,
          height: "100%", background: "linear-gradient(90deg,#55d6c2,#e0fff8)",
        }} />
      </div>
      <div style={{
        position: "absolute", bottom: 0, left: 0, height: 8,
        width: `${sceneProgress * 100}%`, background: "#9ff7e8", opacity: .9,
      }} />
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
    defaultProps={{
      title: "Tech explained",
      scenes: ["A short example."],
      sceneImages: [],
      durationFrames: 300,
    }}
    calculateMetadata={({props}) => ({durationInFrames: props.durationFrames})}
  />
);

registerRoot(Root);
