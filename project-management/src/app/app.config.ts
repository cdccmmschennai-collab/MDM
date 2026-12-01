import { ApplicationConfig, provideBrowserGlobalErrorListeners, provideZoneChangeDetection } from '@angular/core';
import { provideRouter, RouteReuseStrategy } from '@angular/router';
import { KeepAliveRouteStrategy } from './services/keep-alive-route-strategy';
import { AuthInterceptor } from './interceptor/auth.interceptor';

import { routes } from './app.routes';
import { HTTP_INTERCEPTORS, provideHttpClient, withInterceptors, withInterceptorsFromDi } from '@angular/common/http';
import { providePrimeNG } from 'primeng/config';
import Aura from '@primeuix/themes/aura';
import Lara from '@primeuix/themes/lara';

import { provideNoopAnimations } from '@angular/platform-browser/animations';
import { Noir } from '../theme/noir-theme';
import { MessageService } from 'primeng/api';
import { LoaderInterceptor } from './interceptor/loader.interceptor';

export const appConfig: ApplicationConfig = {
  providers: [
    provideBrowserGlobalErrorListeners(),
    provideZoneChangeDetection({ eventCoalescing: true }),
    provideRouter(routes),
    // useExisting so Layout can inject the same instance to clear it on logout
    { provide: RouteReuseStrategy, useExisting: KeepAliveRouteStrategy },
    MessageService,
     provideHttpClient(withInterceptorsFromDi()),
    { provide: HTTP_INTERCEPTORS, useClass: AuthInterceptor, multi: true },     
        // providePrimeNG({
        //     theme: {
        //         preset: Aura
        //     }
        // }),
         providePrimeNG({
            theme: {
                preset: Noir,
                 options: {
                          prefix: 'p',
                          darkModeSelector: '.app-dark', // optional if you want dark mode toggle,
                          scale: 14 
                        }
            }
        }),
        provideNoopAnimations(),
        provideHttpClient(withInterceptorsFromDi()),
    {
      provide: HTTP_INTERCEPTORS,
      useClass: LoaderInterceptor,
      multi: true
    }
  ]
};
