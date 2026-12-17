import { WorkspaceSection } from "@/components/workspace-section";
import { WORKSPACE_SECTION_META } from "@/lib/workspace-section-pages";

export const metadata = WORKSPACE_SECTION_META.monitoring;

export default function Page() {
  return <WorkspaceSection section="monitoring" />;
}
