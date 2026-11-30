// The questions of the testing guide (C4): asked of the demo organization
// "Atlantico Logistica", whose answers are measured (scripts.evaluate_answers
// and scripts.evaluate_data_answers). The last one is about a document only
// admins may read: the right outcome is "no safe answer".
export type GuideGroup = "documents" | "data" | "language" | "permissions";

export const GUIDE_QUESTIONS: { group: GuideGroup; question: string }[] = [
  { group: "documents", question: "Quantos dias \u00fateis de f\u00e9rias tenho por ano?" },
  { group: "documents", question: "At\u00e9 quando posso marcar as f\u00e9rias no portal?" },
  { group: "documents", question: "Quantos dias por semana posso trabalhar em casa?" },
  { group: "documents", question: "Qual \u00e9 o subs\u00eddio mensal de teletrabalho?" },
  { group: "documents", question: "Quantos or\u00e7amentos preciso para uma compra acima de 5 000 euros?" },
  { group: "documents", question: "Qual \u00e9 o or\u00e7amento de forma\u00e7\u00e3o por colaborador?" },
  { group: "data", question: "Quantas faturas pendentes existem por regi\u00e3o?" },
  { group: "language", question: "What is the per diem for meals when travelling?" },
  { group: "language", question: "What is the maximum load per rack bay?" },
  { group: "permissions", question: "Qual \u00e9 a banda salarial E3?" },
];

export const GUIDE_GROUPS: GuideGroup[] = ["documents", "data", "language", "permissions"];

export function askHref(question: string): string {
  return `/assistente?q=${encodeURIComponent(question)}`;
}
