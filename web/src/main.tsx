import { render } from 'preact';
import { configureUi, startFit } from '@studioapps/ui';
import { App } from './app';
import { BASE, navigate } from './router';
import { startTheme } from './theme';

configureUi({ navigate, prefsPrefix: 'fs_ui_', basePath: BASE });
startTheme();
// Scaled to the window, like AstrologyStudio's Fit to screen.
startFit();
render(<App />, document.getElementById('app')!);
