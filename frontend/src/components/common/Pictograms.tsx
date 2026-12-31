import { ReactNode, SVGProps } from 'react';

// The app's own icon set: hairline drawings with exactly one solid part. The
// solid part is what lights up when a destination is selected.
const draw = (outline: ReactNode, solid: ReactNode) => {
  const Pictogram = (props: SVGProps<SVGSVGElement>) => (
    <svg viewBox="0 0 32 32" fill="none" stroke="currentColor" strokeLinejoin="round" {...props}>
      <g className="[&>*]:[vector-effect:non-scaling-stroke]">{outline}</g>
      <g data-solid stroke="none" fill="currentColor">
        {solid}
      </g>
    </svg>
  );
  return Pictogram;
};

export const DisplayPictogram = draw(
  <>
    <path d="M2.5 6.5h27v19h-27z" />
    <path d="M7 21.5h18" />
  </>,
  <path d="M7 11h4v7H7zM14 14h4v4h-4zM21 12.5h4V18h-4z" />
);

export const ThingPictogram = draw(
  <path d="M16 2.5 28 9v14l-12 6.5L4 23V9zM16 16v13.5M16 16l12-7" />,
  <path d="M4 9l12 7v13.5L4 23z" />
);

export const ShelfPictogram = draw(
  <path d="M5.5 2.5v27M26.5 2.5v27M5.5 11.5h21M5.5 23.5h21M9.5 6.5h6v5h-6z" />,
  <path d="M14 15.5h9v8h-9z" />
);

export const OutPictogram = draw(<path d="M9 14.5H4.5v15h23v-15H23M16 9v13" />, <path d="m16 2 6 8H10z" />);

export const TagPictogram = draw(<path d="M3 17 17 3h12v12L15 29z" />, <circle cx="23.5" cy="8.5" r="2.5" />);

export const ReportPictogram = draw(<path d="M5.5 2.5h14l7 7v20h-21zM19.5 2.5v7h7M10 14.5h12M10 18.5h12" />, <path d="M10 22.5h12v3.5H10z" />);

export const PeoplePictogram = draw(
  <>
    <circle cx="11.5" cy="9.5" r="5" />
    <path d="M2.5 28a9 9 0 0 1 18 0z" />
  </>,
  <path d="M22.5 8a4 4 0 1 1 0 8 4 4 0 0 1 0-8zM23 18.5a7 7 0 0 1 6.5 9.5h-7a11 11 0 0 0-3.2-8.5 7 7 0 0 1 3.7-1z" />
);

export const PersonPictogram = draw(<path d="M4.5 29a11.5 11.5 0 0 1 23 0z" />, <circle cx="16" cy="9" r="6" />);

export const TrainingPictogram = draw(<path d="M8 14.5v8c4 4 12 4 16 0v-8M28.5 11v12" />, <path d="M16 4 30 11l-14 7L2 11z" />);

export const DeskPictogram = draw(<path d="M5.5 2.5h21v19h-21zM13 21.5v5M19 21.5v5M8.5 29.5v-3h15v3" />, <path d="M11 7h4v4h-4zM17 7h4v4h-4zM11 13h4v4h-4z" />);

export const ChipPictogram = draw(
  <path d="M7.5 7.5h17v17h-17zM12 7.5v-5M20 7.5v-5M12 29.5v-5M20 29.5v-5M7.5 12h-5M7.5 20h-5M29.5 12h-5M29.5 20h-5" />,
  <path d="M12.5 12.5h7v7h-7z" />
);

export const CardPictogram = draw(<path d="M2.5 6.5h27v19h-27z" />, <path d="M2.5 11h27v4h-27z" />);

export const GaugePictogram = draw(<path d="M2.5 25.5a13.5 13.5 0 0 1 27 0zM16 12v4M6 19l3 2M26 19l-3 2" />, <path d="m22 14-4 11.5h-5z" />);

export const LeavePictogram = draw(<path d="M18 2.5H5.5v27H18M12 16h12" />, <path d="m30 16-8 5V11z" />);

export const MorePictogram = draw(
  null,
  <>
    <circle cx="6" cy="16" r="2" />
    <circle cx="16" cy="16" r="2" />
    <circle cx="26" cy="16" r="2" />
  </>
);
