import { createInboxServer } from "./api/routes.js";
import { env } from "./config/env.js";

const server = createInboxServer();

server.listen(env.port, "0.0.0.0", () => {
  console.log(`inbox-agent listening on 0.0.0.0:${env.port}`);
});
