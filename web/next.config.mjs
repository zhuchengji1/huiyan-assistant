const apiOrigin=process.env.HUIYAN_API_ORIGIN||'http://127.0.0.1:8791';
export default {
  experimental: {proxyTimeout: 240000},
  basePath: '/huiyan',
  async rewrites() { return [{ source: '/api/:path*', destination: apiOrigin+'/api/:path*' },{ source: '/api/:path*', destination: apiOrigin+'/api/:path*',basePath:false }]; },
  async redirects(){return ['/', '/assistant','/reading','/practice','/admin','/learn/:id','/practice/:id'].map(source=>({source,destination:'/huiyan'+(source==='/'?'':source),basePath:false,permanent:false}));},
  async headers() { return [{source:'/:path*',headers:[{key:'X-Content-Type-Options',value:'nosniff'},{key:'Referrer-Policy',value:'same-origin'}]}]; },
};
