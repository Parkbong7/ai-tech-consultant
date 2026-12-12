import { createInboxServer } from "./api/routes.js";
import { env } from "./config/env.js";

const server = createInboxServer();

server.listen(env.port, () => {
  console.log(`inbox-agent listening on :${env.port}`);
});
