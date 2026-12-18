import { VoicePlayground } from "./VoicePlayground";
import { ManualPlayground } from "./ManualPlayground";

export function Playground({ isolated = false }: { isolated?: boolean }) {
  return isolated ? <ManualPlayground isolated /> : <VoicePlayground />;
}
