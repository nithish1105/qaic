import type { Metadata } from "next";
import { RequestsQueueView } from "@/components/admin/RequestsQueueView";

export const metadata: Metadata = {
  title: "Q-WATER AP — Farmer Water Requests Queue",
};

export default function AdminRequestsPage() {
  return <RequestsQueueView />;
}
