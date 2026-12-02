// src/environments/environment.ts
export const environment = {
  production: false,        // Set to `false` for development environment
  apiUrl: '/api/' 
  
    // Relative: goes through the ng serve proxy (src/proxy.conf.json) to Django on :8000, so forwarded ports work
};
