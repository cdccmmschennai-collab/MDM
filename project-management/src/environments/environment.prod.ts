// src/environments/environment.prod.ts
export const environment = {
  production: true,         // Set to `true` for production
  apiUrl: 'http://192.168.10.235:81/api/'           // Use relative path - nginx will proxy to backend
};
