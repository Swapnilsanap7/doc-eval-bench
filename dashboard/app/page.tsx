import rawResults from "@/public/results.json";
import { DashboardClient } from "@/components/DashboardClient";
import type { BenchmarkResults } from "@/types/results";

export default function HomePage() {
  const data = rawResults as unknown as BenchmarkResults;
  return <DashboardClient data={data} />;
}
