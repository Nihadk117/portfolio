import { defineConfig } from '@playwright/test';
export default defineConfig({
 testDir:'./browser-tests',
 use:{baseURL:'http://127.0.0.1:4322/portfolio/'},
 webServer:{command:'npx astro preview --host 127.0.0.1 --port 4322',url:'http://127.0.0.1:4322/portfolio/',reuseExistingServer:false,timeout:90000}
});
