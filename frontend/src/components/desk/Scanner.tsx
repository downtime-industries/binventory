import { useEffect, useRef, useState } from 'react';
import jsQR from 'jsqr';
import { cx } from '../../lib/cx';
import { Button } from '../ui';

const FACING = 'deskCamera';
const READ_EVERY_MS = 150;
// Plenty for a label held up to the camera, and quick to read on an old tablet.
const READ_WIDTH = 640;

const problemWith = (error: unknown) => {
  if (!navigator.mediaDevices) return 'The camera only works when this page is opened over https.';
  const name = (error as Error)?.name;
  if (name === 'NotAllowedError') return "This page isn't allowed to use the camera. Allow it in the browser's settings.";
  if (name === 'NotFoundError') return "This device doesn't have a camera.";
  return "Couldn't start the camera. Another app may be using it.";
};

// Shows the camera and reports every QR code it sees.
const Scanner = ({ onRead }: { onRead: (text: string) => void }) => {
  const video = useRef<HTMLVideoElement>(null);
  const report = useRef(onRead);
  report.current = onRead;
  // On a stand, the camera facing people is the one they can hold a tool up to.
  const [facing, setFacing] = useState(() => localStorage.getItem(FACING) ?? 'user');
  const [problem, setProblem] = useState<string | null>(null);

  useEffect(() => {
    let stream: MediaStream | undefined;
    let timer: ReturnType<typeof setInterval> | undefined;
    let stopped = false;
    const stop = () => {
      clearInterval(timer);
      stream?.getTracks().forEach((track) => track.stop());
    };

    const start = async () => {
      setProblem(null);
      stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: { ideal: facing } } });
      const view = video.current;
      if (stopped || !view) return stop();
      view.srcObject = stream;
      await view.play();
      const canvas = document.createElement('canvas');
      const context = canvas.getContext('2d', { willReadFrequently: true });
      if (stopped || !context) return stop();
      timer = setInterval(() => {
        if (!view.videoWidth) return;
        canvas.width = Math.min(READ_WIDTH, view.videoWidth);
        canvas.height = Math.round((canvas.width * view.videoHeight) / view.videoWidth);
        context.drawImage(view, 0, 0, canvas.width, canvas.height);
        const { data, width, height } = context.getImageData(0, 0, canvas.width, canvas.height);
        const code = jsQR(data, width, height, { inversionAttempts: 'dontInvert' });
        if (code?.data) report.current(code.data);
      }, READ_EVERY_MS);
    };
    start().catch((error) => {
      if (!stopped) setProblem(problemWith(error));
      stop();
    });

    return () => {
      stopped = true;
      stop();
    };
  }, [facing]);

  const turnAround = () => {
    const next = facing === 'user' ? 'environment' : 'user';
    localStorage.setItem(FACING, next);
    setFacing(next);
  };

  return (
    <div>
      {problem ? (
        <p role="alert" className="rounded-lg border border-danger p-5 text-danger">
          {problem}
        </p>
      ) : (
        <video
          ref={video}
          muted
          playsInline
          aria-label="Camera"
          className={cx(
            'aspect-[4/3] max-h-[60vh] w-full rounded-lg border border-green bg-black object-cover',
            // Like a mirror, so moving the tool goes the way people expect.
            facing === 'user' && '-scale-x-100'
          )}
        />
      )}
      <Button onClick={turnAround} className="mt-4 !min-h-[48px]">
        use the other camera
      </Button>
    </div>
  );
};

export default Scanner;
