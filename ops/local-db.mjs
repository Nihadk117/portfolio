import { PGlite } from '@electric-sql/pglite';
import { PGLiteSocketServer } from '@electric-sql/pglite-socket';
import { vector } from '@electric-sql/pglite-pgvector';

const db = await PGlite.create('.cache/postgres', {extensions: {vector}});
const server = new PGLiteSocketServer({db, port: 55432, host: '127.0.0.1'});
await server.start();
console.log('Portfolio development database listening on 127.0.0.1:55432');
process.on('SIGINT', async () => {await server.stop(); await db.close(); process.exit(0);});

