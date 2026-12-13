// Run manually after replacing the source art. The site and portable editors
// ship the precomputed variants, so ordinary content edits do not need Node.
const path = require('node:path');
const fs = require('node:fs');
const sharp = require('sharp');
const assets = path.resolve(__dirname, '../assets');
const output = path.join(assets, 'optimized');
const image = file => sharp(path.join(assets, file));
const webp = { quality: 86, smartSubsample: true, effort: 6 };

async function variants(source, widths, options = webp) {
  const {name} = path.parse(source);
  for (const width of widths) {
    await image(source).resize(width).webp(options)
      .toFile(path.join(output, `${name}-${width}.webp`));
  }
}

async function optimize() {
  fs.mkdirSync(output, {recursive: true});
  await image('logo.jpg').resize(64).png({palette: true, effort: 9})
    .toFile(path.join(output, 'logo-icon.png'));
  for (const file of ['logo.jpg', 'logo-night-hires.png']) {
    await variants(file, [288, 480, 720], {...webp, quality: 92, alphaQuality: 94});
  }
  await image('seu-watermark.png').greyscale()
    .webp({quality: 74, alphaQuality: 78, effort: 6})
    .toFile(path.join(output, 'seu-watermark.webp'));

  for (const file of ['default-male-v3', 'default-female-v2', 'default-student-v2']) {
    await variants(`people/${file}.webp`, [272, 400]);
  }
  for (const file of fs.readdirSync(path.join(assets, 'campus')).sort()) {
    if (file.endsWith('.webp')) await variants(`campus/${file}`, [420, 768, 1152]);
  }
  // Keep the original WebP fallback URLs available to older browsers.
  for (const width of [760, 1248, 1600, 2352]) {
    await image('seu-auditorium.webp').resize(width).webp(webp)
      .toFile(path.join(assets, `seu-auditorium-${width}.webp`));
  }
  for (const width of [720, 1120, 1600, 2240, 3813]) {
    await image('seu-auditorium.webp').resize(width)
      .avif({quality: 62, effort: 6, chromaSubsampling: '4:4:4'})
      .toFile(path.join(output, `seu-auditorium-${width}.avif`));
  }
}

optimize().catch(error => { console.error(error); process.exitCode = 1; });
