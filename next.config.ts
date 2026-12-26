import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // Development only: lets the app also be opened at 127.0.0.1:3000, so an
  // attorney (localhost) and a client (127.0.0.1) can be signed in side by side.
  allowedDevOrigins: ["127.0.0.1"],
  // No "N" badge in the corner during development (clean screen recordings). Errors still show.
  devIndicators: false,
};

export default nextConfig;
