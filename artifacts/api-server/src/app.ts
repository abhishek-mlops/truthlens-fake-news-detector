import express, { type Express } from "express";
import cors from "cors";
import pinoHttp from "pino-http";
import router from "./routes";
import { logger } from "./lib/logger";

const app: Express = express();

app.use(
  pinoHttp({
    logger,
    serializers: {
      req(req) {
        return {
          id: req.id,
          method: req.method,
          url: req.url?.split("?")[0],
        };
      },
      res(res) {
        return {
          statusCode: res.statusCode,
        };
      },
    },
  }),
);
app.use(cors());
app.use(express.json({ limit: "3mb" }));
app.use(express.urlencoded({ extended: true }));

app.use("/api/truthlens", async (req, res) => {
  try {
    const method = req.method.toUpperCase();
    const hasBody = method !== "GET" && method !== "HEAD";
    const upstream = await fetch(
      `http://127.0.0.1:${process.env.TRUTHLENS_PORT ?? "5187"}${req.originalUrl}`,
      {
        method,
        headers: { "content-type": "application/json" },
        body: hasBody ? JSON.stringify(req.body ?? {}) : undefined,
      },
    );

    const contentType = upstream.headers.get("content-type");
    if (contentType) res.setHeader("content-type", contentType);
    res.status(upstream.status);
    res.send(Buffer.from(await upstream.arrayBuffer()));
  } catch (err) {
    req.log.error({ err, path: req.path }, "TruthLens Flask service unavailable");
    res.status(503).json({
      error: "TruthLens verification service is temporarily unavailable.",
    });
  }
});

app.use("/api", router);

export default app;
