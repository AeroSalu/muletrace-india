import type { NextConfig } from 'next';

const dev = process.env.NODE_ENV === 'development';

// Production is a static site served by the API itself. In development, API calls go to the local server.
const config: NextConfig = dev
  ? { rewrites: async () => [{ source: '/api/:path*', destination: 'http://127.0.0.1:8000/api/:path*' }] }
  : { output: 'export' };

export default config;
