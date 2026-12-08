import { render } from 'preact';
import { configureUi } from '@studioapps/ui';
import { App } from './app';
import { BASE, navigate } from './router';
import { startTheme } from './theme';

configureUi({ navigate, prefsPrefix: 'fs_ui_', basePath: BASE });
startTheme();
render(<App />, document.getElementById('app')!);
