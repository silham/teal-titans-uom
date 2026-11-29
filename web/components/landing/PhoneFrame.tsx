/** A phone outline around a real screenshot of one of the apps (web/public/apps/). */
export default function PhoneFrame({ src, alt, className = "" }: { src: string; alt: string; className?: string }) {
  return (
    <div className={`phone-frame ${className}`}>
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img src={src} alt={alt} width={510} height={1135} loading="lazy" />
    </div>
  );
}
