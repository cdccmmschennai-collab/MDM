import { bootstrapApplication } from '@angular/platform-browser';
import { appConfig } from './app/app.config';
import { App } from './app/app';

import { MS_REDIRECT_PATH } from './app/services/auth.service';

if (window.location.pathname.endsWith(MS_REDIRECT_PATH)) {
  // Microsoft sign-in popup lands here: hand Microsoft's answer back to the login page (MSAL closes
  // the popup). The application itself is not started inside the popup.
  import('@azure/msal-browser/redirect-bridge')
    .then(m => m.broadcastResponseToMainFrame())
    .catch((err) => console.error(err));
} else {
  bootstrapApplication(App, appConfig)
    .catch((err) => console.error(err));
}
