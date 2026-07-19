import { useState, useEffect } from 'react';
import { attachmentsAPI } from '../../api/api';

interface AuthenticatedImageProps {
  src: string; // relative API path, e.g. attachment.thumbnail_url
  alt: string;
  className?: string;
  onClick?: () => void;
}

// Attachment content lives behind auth (bearer token + workspace header),
// so a plain <img src="..."> can't load it - the browser won't attach
// those headers to that request. Fetches via the authenticated axios
// client instead and renders the resulting blob: URL.
const AuthenticatedImage = ({ src, alt, className, onClick }: AuthenticatedImageProps) => {
  const [objectUrl, setObjectUrl] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    let createdUrl: string | null = null;

    setObjectUrl(null);

    attachmentsAPI
      .fetchAsObjectUrl(src)
      .then((url) => {
        if (cancelled) {
          URL.revokeObjectURL(url);
          return;
        }
        createdUrl = url;
        setObjectUrl(url);
      })
      .catch(() => {
        // Leave objectUrl null - falls back to the loading placeholder below.
      });

    return () => {
      cancelled = true;
      if (createdUrl) URL.revokeObjectURL(createdUrl);
    };
  }, [src]);

  if (!objectUrl) {
    return <div className={`animate-pulse bg-gray-200 dark:bg-gray-700 ${className || ''}`} />;
  }

  return <img src={objectUrl} alt={alt} className={className} onClick={onClick} />;
};

export default AuthenticatedImage;
