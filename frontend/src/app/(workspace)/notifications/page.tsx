import { WorkspaceSection } from "@/components/workspace-section";
import { WORKSPACE_SECTION_META } from "@/lib/workspace-section-pages";

export const metadata = WORKSPACE_SECTION_META.notifications;

export default function Page() {
  return <WorkspaceSection section="notifications" />;
}
