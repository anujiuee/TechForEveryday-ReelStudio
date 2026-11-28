import React from 'react';
import {registerRoot, Composition, AbsoluteFill, Audio, staticFile} from 'remotion';
import Scene from './Scene';
import config from '../project.json';

const Movie: React.FC = () => <AbsoluteFill>
  <Scene />
  {config.audio ? <Audio src={staticFile(config.audio)} /> : null}
</AbsoluteFill>;

const Root: React.FC = () => <Composition id="Reel" component={Movie}
  width={1080} height={1920} fps={config.fps}
  durationInFrames={config.durationInFrames} />;
registerRoot(Root);
