
const s = $json.structured;
const now = new Date().toISOString().replace(/[:T]/g, '-').split('.')[0];

const md = `# Zusammenfassung

## 🧠 Idee
${s.Idee.map(x => `- ${x}`).join('\n')}

## ❤️ Emotion
${s.Emotion.map(x => `- ${x}`).join('\n')}

## 🔄 Handlung
${s.Handlung.map(x => `- ${x}`).join('\n')}

## ❓ Offene Fragen
${s["offene Fragen"].map(x => `- ${x}`).join('\n')}
`;

return [
  {
    json: {},
    binary: {
      data: {
        data: Buffer.from(md).toString('base64'),
        mimeType: 'text/markdown',
        fileName: `zusammenfassung_${now}.md`
      }
    }
  }
];
