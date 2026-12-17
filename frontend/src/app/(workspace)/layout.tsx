import { AuthProvider } from "@/lib/auth";
import { Shell } from "@/components/shell";
import "@/styles/workspace.css";

export default function WorkspaceLayout({
  children,
}: Readonly<{ children: React.ReactNode }>) {
  return (
    <div className="qwater-workspace">
      <AuthProvider>
        <Shell>{children}</Shell>
      </AuthProvider>
    </div>
  );
}
