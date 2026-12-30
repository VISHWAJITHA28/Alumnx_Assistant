import type { Metadata } from "next";
import { DashboardApp } from "@/components/dashboard/DashboardApp";

export const metadata: Metadata = { title: "Assistant analytics, Alumnx AI Labs", robots: { index: false } };

export default function DashboardPage() {
  return <DashboardApp />;
}
