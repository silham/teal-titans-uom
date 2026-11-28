/** The PharmaLens logo, shown beside the name. Made by scripts/make_brand_assets.py. */
export default function BrandMark() {
  return (
    <span className="brand-mark" aria-hidden>
      <img src="/logo.png" alt="" width={32} height={32} />
    </span>
  );
}
