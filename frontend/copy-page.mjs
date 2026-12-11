import { copyFile } from 'node:fs/promises';

await copyFile('index.html', '../src/behavioral_signal_analysis/review_assets/index.html');
