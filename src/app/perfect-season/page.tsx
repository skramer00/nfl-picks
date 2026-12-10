import type { Metadata } from "next";
import PerfectSeason from "./PerfectSeason";

export const metadata: Metadata = {
  title: "Perfect Season | Pretzel Quest",
  description: "Spin NFL franchises, draft a roster, and try to finish 17–0.",
};

export default function Page() {
  return <PerfectSeason />;
}
