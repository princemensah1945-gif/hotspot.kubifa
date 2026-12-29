export const styles = {
    // text topoloy
    text: {
        h1: 'text-[25px] md:text-[30px] xl:text-[30px] font-bold font-display text-[var(--main-dark)]',
        h2: 'text-[22px] md:text-[27px] xl:text-[27px] font-bold font-display text-[var(--main-dark)]',
        h3: 'text-[18px] md:text-[22px] xl:text-[22px] font-medium font-display text-[var(--muted)]',
        h4: 'text-[16px] md:text-[20px] xl:text-[20px] font-medium font-display text-[var(--muted)]',
        h5: 'text-[13px] md:text-[16px] xl:text-[16px] font-medium font-display text-[var(--muted)]',
        h6: 'text-[14px] md:text-[18px] xl:text-[18px] font-bold font-display text-[var(--muted)]',
        label: 'text-[13px] md:text-[15px] xl:text-[16px] font-medium font-sans text-[var(--muted)]',
        hint: 'text-[11px] md:text-[13px] xl:text-[12px] tracking-[0.06em] font-medium font-sans text-[var(--muted)]',
    },

    // backgrounds
    bg: {
        glass: 'bg-white/15 transition hover:bg-white/25',
        glassBlur: 'bg-white/15 backdrop-blur transition hover:bg-white/25',
        darkBlur: 'bg-black/30 backdrop-blur',
    },

    //forms 
    form: {
        title: 'text-[27px] md:text-[33px] xl:text-4xl font-display font-bold capitalize text-[var(--main-dark)]',
        label: 'text-[13px] md:text-[15px] xl:text-base font-sans font-medium capitalize  text-[var(--muted)]',
        input: [
            'rounded-lg border border-[var(--text)] bg-[var(--bg-main)] px-3.5 py-2.5 md:py-3 xl:py-3.5',
            'text-[var(--main-dark)] shadow-sm transition',
            'placeholder:text-[color-mix(in_srgb,var(--muted)_60%,transparent)]',
            'focus:border-[var(--accent)] focus:outline-none',
            'focus:ring-0.5 focus:ring-[color-mix(in_srgb,var(--accent)_25%,transparent)]',
            'aria-invalid:border-[var(--danger)]',
            'disabled:opacity-70',
        ].join(' '),
        link: 'text-sm md:text-base text-[var(--accent)] transition hover:text-[color-mix(in_srgb,var(--accent)_75%,transparent)]',  
        importMessage: 'text-xs md:text-sm xl:text-base font-mono font-semibold  text-[var(--muted)] ' , 
        notice: 'm-0 mb-4 rounded-lg border border-[color-mix(in_srgb,var(--danger)_10%,transparent)] bg-[color-mix(in_srgb,var(--danger)_6%,transparent)] px-3 py-2.5 text-sm text-[var(--danger)]',
    },

    // buttons
    button: {
         primary: 'bg-[var(--accent)] text-white rounded-lg px-4 py-3 md:py-4 xl:py-4 text-sm md:text-[23px] xl:text-[20px] font-semibold font-mono transition hover:bg-[color-mix(in_srgb,var(--accent)_75%,transparent)] disabled:cursor-not-allowed disabled:opacity-60',
         primarySmall: 'bg-[var(--accent)] text-white rounded-md px-3 py-3 md:py-2.5 text-[13px] md:text-[18px] xl:text-base font-semibold font-mono transition hover:bg-[color-mix(in_srgb,var(--accent)_75%,transparent)] disabled:cursor-not-allowed disabled:opacity-60',
         secondary: 'bg-[var(--bg-main)] text-[var(--accent)] rounded-lg  px-4 py-2.5 text-sm font-semibold tracking-[0.08em] transition hover:bg-[color-mix(in_srgb,var(--accent)_10%,transparent)] disabled:cursor-not-allowed disabled:opacity-60',
         danger: 'bg-[var(--danger)] text-[var(--bg-main)] rounded-lg px-4 py-2.5 text-sm font-semibold tracking-[0.08em] transition hover:bg-[color-mix(in_srgb,var(--danger)_75%,transparent)] disabled:cursor-not-allowed disabled:opacity-60',
         pending: 'bg-[var(--pending)] text-[var(--bg-main)] rounded-lg px-4 py-2.5 text-sm font-semibold tracking-[0.08em] transition hover:bg-[color-mix(in_srgb,var(--pending)_75%,transparent)] disabled:cursor-not-allowed disabled:opacity-60',
         success: 'bg-[var(--success)] text-[var(--bg-main)] rounded-lg px-4 py-2.5 text-sm font-semibold tracking-[0.08em] transition hover:bg-[color-mix(in_srgb,var(--success)_75%,transparent)] disabled:cursor-not-allowed disabled:opacity-60',
    },

    //padding
    padding: {
        main: 'py-2 px-4 md:py-3 md:px-6 xl:py-4 xl:px-8',
        less: 'px-2 md:px-4 xl:px-6',
    },

    //height
    height: {
        main: 'h-16 md:h-20 xl:h-20',
    },

    // table
    table: {
        title: 'text-[18px] md:text-[20px] xl:text-[20px] font-bold font-display text-[var(--main-dark)]',
        header: 'text-[12px] md:text-[15px] xl:text-[16px] font-display font-semibold  text-[var(--main-dark)] py-4',
        cellMuted: 'text-[11px] md:text-[12px] xl:text-[13.5px] font-medium text-[var(--muted)]',
        cellActive: 'text-[13px] md:text-[14px] xl:text-[15px] font-medium text-[var(--main-dark)]',
        Showing: 'text-[11px] md:text-[12px] xl:text-[13.5px] font-medium text-[var(--muted)]',
        nextforPrev: 'grid h-8 w-8 place-items-center rounded-lg border border-[var(--text)] transition hover:border-[var(--accent)] hover:text-[var(--accent)] disabled:cursor-not-allowed disabled:opacity-40',
    },

    // modal shell
    modal: {
        overlay: 'fixed inset-0 z-50 flex items-center justify-center bg-[color-mix(in_srgb,var(--main-dark)_55%,transparent)] p-4',
        panel: 'max-h-[70vh] md:max-w-2xl xl:max-w-3xl w-full overflow-y-auto rounded-2xl border border-[var(--text)] bg-[var(--bg-main)] p-5 shadow-panel md:p-7',
        header: 'mb-5 flex items-start justify-between gap-4',
        title: 'm-0 font-display text-xl font-bold text-[var(--main-dark)] md:text-2xl',
        description: 'm-0 mt-1 text-base text-[var(--muted)]',
        close: 'grid h-9 w-9 shrink-0 place-items-center rounded-lg border border-[var(--text)] text-[var(--muted)] transition hover:border-[var(--danger)] hover:text-[var(--danger)] disabled:opacity-50',
        notice: 'm-0 mb-4 rounded-lg border border-[color-mix(in_srgb,var(--danger)_10%,transparent)] bg-[color-mix(in_srgb,var(--danger)_6%,transparent)] px-3 py-2.5 text-sm text-[var(--danger)]',
    },

}