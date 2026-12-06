import React from "react";
import {
  AbsoluteFill, Audio, Composition, Img, interpolate, registerRoot,
  staticFile, useCurrentFrame, useVideoConfig,
} from "remotion";

const clamp = (value, min = 0, max = 1) => Math.max(min, Math.min(max, value));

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
  const progress = clamp(localFrame / sceneDuration);
  const intro = interpolate(localFrame, [0, 12], [0, 1], {extrapolateRight: "clamp"});
  const outro = interpolate(localFrame, [sceneDuration - 10, sceneDuration], [1, 0.88], {
    extrapolateLeft: "clamp", extrapolateRight: "clamp",
  });

  // Each scene gets a distinct camera path; this is intentional motion design,
  // not the same zoom preset repeated three times.
  const motion = [
    {from: 1.02, to: 1.20, x: -18, y: 12, rotate: -0.35},
    {from: 1.18, to: 1.05, x: 18, y: -12, rotate: 0.28},
    {from: 1.06, to: 1.22, x: 0, y: 18, rotate: 0},
  ][index % 3];
  const zoom = interpolate(progress, [0, 1], [motion.from, motion.to]);
  const driftX = interpolate(progress, [0, 1], [motion.x, -motion.x]);
  const driftY = interpolate(progress, [0, 1], [motion.y, -motion.y]);
  const rotation = interpolate(progress, [0, 1], [motion.rotate, -motion.rotate]);
  const transitionIn = interpolate(localFrame, [0, 9], [0, 1], {extrapolateRight: "clamp"});
  const transitionOut = interpolate(localFrame, [sceneDuration - 8, sceneDuration], [1, 0], {
    extrapolateLeft: "clamp", extrapolateRight: "clamp",
  });
  const words = (scenes[index] || "").trim().split(/\s+/).filter(Boolean);
  const visibleCount = Math.max(1, Math.ceil(progress * words.length));
  const visibleWords = words.slice(0, visibleCount);
  const image = sceneImages[index];
  const previousImage = index > 0 ? sceneImages[index - 1] : null;
  const titleOpacity = interpolate(localFrame, [0, 14], [0, 1], {extrapolateRight: "clamp"});
  const sceneLabel = ["THE SURPRISE", "THE REASON", "THE TAKEAWAY"][index % 3];

  return (
    <AbsoluteFill style={{backgroundColor: "#050914", color: "white", fontFamily: '"Noto Sans Devanagari", "Noto Sans", Arial, sans-serif'}}>
      <Audio src={staticFile("voice.mp3")} />
      {image ? (
        <>
          <Img src={staticFile(image)} style={{
            position: "absolute", width: "110%", height: "110%", left: "-5%", top: "-5%",
            objectFit: "cover", filter: "blur(18px) brightness(.48) saturate(1.3)",
            transform: `scale(${1.12 + zoom * .025}) translate(${-driftX * .45}px, ${-driftY * .45}px)`,
          }} />
          {previousImage && localFrame < 10 ? (
            <Img src={staticFile(previousImage)} style={{
              position: "absolute", width: "100%", height: "100%", objectFit: "cover",
              opacity: 1 - transitionIn, transform: "scale(1.08)",
              filter: "saturate(1.1) contrast(1.05)",
            }} />
          ) : null}
          <Img src={staticFile(image)} style={{
            position: "absolute", width: "100%", height: "100%", objectFit: "cover",
            opacity: transitionIn,
            transform: `translate(${driftX}px, ${driftY}px) scale(${zoom}) rotate(${rotation}deg)`,
            filter: "saturate(1.18) contrast(1.08)",
          }} />
        </>
      ) : (
        <AbsoluteFill style={{background: "radial-gradient(circle at 50% 35%, #25466b, #050914 72%)"}} />
      )}
      <AbsoluteFill style={{
        background: "linear-gradient(180deg, rgba(3,8,18,.62) 0%, rgba(3,8,18,.04) 34%, rgba(3,8,18,.16) 52%, rgba(3,8,18,.94) 100%)",
      }} />
      <AbsoluteFill style={{
        opacity: 0.28,
        background: "radial-gradient(ellipse at 50% 42%, transparent 28%, rgba(0,0,0,.9) 100%)",
      }} />
      <div style={{
        position: "absolute", top: 62, left: 48, right: 48,
        display: "flex", justifyContent: "space-between", alignItems: "center",
        opacity: titleOpacity,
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
        textShadow: "0 3px 22px #000", opacity: titleOpacity,
        transform: `translateY(${(1 - titleOpacity) * 18}px)`,
      }}>{title}</div>

      <div style={{
        position: "absolute", left: 38, right: 38, bottom: 94,
        padding: "30px 30px 28px", borderRadius: 25,
        background: "linear-gradient(135deg, rgba(5,14,29,.93), rgba(9,25,43,.86))",
        border: "1px solid rgba(159,247,232,.52)",
        boxShadow: "0 18px 55px rgba(0,0,0,.48)",
        opacity: intro * outro,
        transform: `translateY(${(1 - intro) * 24}px) scale(${.985 + intro * .015})`,
      }}>
        <div style={{
          display: "flex", justifyContent: "space-between", alignItems: "center",
          marginBottom: 17,
        }}>
          <div style={{fontSize: 18, fontWeight: 800, letterSpacing: 2, color: "#9ff7e8"}}>
            {sceneLabel}
          </div>
          <div style={{fontSize: 17, color: "#ffffffbb", fontWeight: 700}}>
            {String(index + 1).padStart(2, "0")} / {String(scenes.length).padStart(2, "0")}
          </div>
        </div>
        <div style={{
          fontSize: 36, fontWeight: 780, lineHeight: 1.25,
          overflowWrap: "anywhere", textShadow: "0 2px 12px #0008",
        }}>
          {visibleWords.map((word, wordIndex) => (
            <span key={wordIndex} style={{
              display: "inline-block", marginRight: 9,
              color: wordIndex === visibleCount - 1 ? "#9ff7e8" : "white",
              opacity: wordIndex === visibleCount - 1 ? 1 : .96,
              transform: wordIndex === visibleCount - 1 ? "translateY(-2px)" : "none",
            }}>{word}</span>
          ))}
        </div>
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
        position: "absolute", top: 0, left: 0, right: 0, height: 7,
        background: "#9ff7e8", opacity: .85 * (1 - transitionIn) * (1 - transitionOut),
        transform: `scaleX(${transitionIn})`, transformOrigin: "left",
      }} />
      <div style={{
        position: "absolute", bottom: 0, left: 0, height: 8,
        width: `${progress * 100}%`, background: "#9ff7e8", opacity: .9,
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
      sceneTimings: [],
      durationFrames: 300,
    }}
    calculateMetadata={({props}) => ({durationInFrames: props.durationFrames})}
  />
);

registerRoot(Root);
