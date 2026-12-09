// Redirect load test. Run via docker compose (see loadtest/README.md).
//   TARGET   base URL of the API under test
//   RATE     target requests per second (constant arrival rate)
//   DURATION e.g. 30s
import http from "k6/http";
import { check } from "k6";

const TARGET = __ENV.TARGET || "http://app:8000";

export const options = {
  scenarios: {
    redirects: {
      executor: "constant-arrival-rate",
      rate: Number(__ENV.RATE || 200),
      timeUnit: "1s",
      duration: __ENV.DURATION || "30s",
      preAllocatedVUs: 50,
      maxVUs: 400,
    },
  },
  thresholds: { http_req_failed: ["rate<0.01"] },
  summaryTrendStats: ["avg", "med", "p(90)", "p(95)", "p(99)", "max"],
};

export function setup() {
  // A fresh link per run. Create is rate-limited, so retry on 429.
  for (let i = 0; i < 20; i++) {
    const res = http.post(`${TARGET}/api/links`, JSON.stringify({ url: "https://example.com/load" }), {
      headers: { "Content-Type": "application/json" },
    });
    if (res.status === 201) return { code: res.json("code") };
  }
  throw new Error("could not create a link for the test");
}

export default function (data) {
  const res = http.get(`${TARGET}/${data.code}`, { redirects: 0 });
  check(res, { "is 302": (r) => r.status === 302 });
}
