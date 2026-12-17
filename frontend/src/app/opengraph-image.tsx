import { ImageResponse } from "next/og";

export const size = { width: 1200, height: 630 };
export const contentType = "image/png";

export default function OpenGraphImage() {
  return new ImageResponse(
    (
      <div
        style={{
          width: "100%",
          height: "100%",
          display: "flex",
          flexDirection: "column",
          justifyContent: "space-between",
          padding: "56px 64px",
          background:
            "radial-gradient(circle at 78% 28%, rgba(45, 226, 230, 0.22), transparent 50%), radial-gradient(circle at 18% 82%, rgba(123, 211, 137, 0.14), transparent 46%), #04121F",
          color: "#ECF6FA",
          fontFamily: "sans-serif",
        }}
      >
        <div style={{ display: "flex", alignItems: "center", gap: "18px" }}>
          <div
            style={{
              width: "56px",
              height: "56px",
              borderRadius: "12px",
              border: "2px solid rgba(45, 226, 230, 0.55)",
              background: "#071A2C",
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
              color: "#2DE2E6",
              fontSize: "28px",
              fontWeight: 700,
            }}
          >
            Q
          </div>
          <div style={{ display: "flex", flexDirection: "column" }}>
            <span style={{ color: "#2DE2E6", fontSize: "16px", letterSpacing: "0.24em" }}>
              Q-WATER AP // v0.4.0
            </span>
            <span style={{ color: "#9BB4C7", fontSize: "14px", marginTop: "4px" }}>
              ANDHRA PRADESH DECISION SUPPORT SYSTEM
            </span>
          </div>
        </div>

        <div style={{ display: "flex", flexDirection: "column", maxWidth: "920px" }}>
          <h1
            style={{
              fontSize: "58px",
              lineHeight: 1.08,
              fontWeight: 600,
              margin: 0,
              color: "#ECF6FA",
            }}
          >
            Equitable Water Governance from Reservoir to Tail-End Field
          </h1>
          <p
            style={{
              marginTop: "20px",
              fontSize: "24px",
              lineHeight: 1.4,
              color: "#A5BED0",
            }}
          >
            FAO-56 Crop Demand · Classical MILP Allocation · Godavari–Krishna Inter-Basin
            Scenarios · Experimental QAOA Benchmark
          </p>
        </div>

        <div
          style={{
            display: "flex",
            justifyContent: "space-between",
            alignItems: "center",
            borderTop: "1px solid rgba(143, 214, 232, 0.22)",
            paddingTop: "22px",
            fontSize: "16px",
            color: "#FFB454",
          }}
        >
          <span>Advisory Decision Support Only · Dam & Canal Control Remains Human-Authorized</span>
          <span style={{ color: "#7BD389" }}>EN · TE · HI · TA</span>
        </div>
      </div>
    ),
    { ...size }
  );
}
