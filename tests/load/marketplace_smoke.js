import http from "k6/http";
import { check, sleep } from "k6";

const baseUrl = (__ENV.FIXIT_BASE_URL || "http://127.0.0.1:8000").replace(/\/$/, "");

export const options = {
  stages: [
    { duration: "30s", target: 10 },
    { duration: "60s", target: 10 },
    { duration: "15s", target: 0 },
  ],
  thresholds: {
    http_req_failed: ["rate<0.01"],
    http_req_duration: ["p(95)<500"],
  },
};

export default function () {
  const health = http.get(`${baseUrl}/api/v1/health`);
  check(health, {
    "health endpoint returns 200": (response) => response.status === 200,
  });

  const categories = http.get(`${baseUrl}/api/v1/public/categories`);
  check(categories, {
    "public categories endpoint returns 200": (response) => response.status === 200,
  });

  sleep(1);
}
