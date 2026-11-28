import React from 'react';
import {AbsoluteFill, useCurrentFrame, useVideoConfig, interpolate, spring} from 'remotion';

// Replace this placeholder with original artwork and narration-timed scenes.
// Remotion renders frames: use these hooks, not timers or CSS animations.
export default function Scene() {
  const frame = useCurrentFrame();
  const {fps} = useVideoConfig();
  const enter = spring({frame, fps, config: {damping: 20}});
  return <AbsoluteFill style={{backgroundColor: '#f3f0e8', color: '#183c37',
    justifyContent: 'center', alignItems: 'center', fontFamily: 'sans-serif'}}>
    <div style={{fontSize: 76, fontWeight: 800, transform: `translateY(${(1-enter)*80}px)`}}>
      Replace with your story
    </div>
  </AbsoluteFill>;
}
