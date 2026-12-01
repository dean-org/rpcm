'use client';

import { useState, useRef } from 'react';
import { useRouter } from '@/i18n/navigation';
import { useParams } from 'next/navigation';

import { useIntakeForms } from '@/features/intake-form/hooks/useIntakeForms';
import { useRegister } from '@/context/RegisterContext';
import { useVCConfigs } from '@/features/register/hooks/useVCConfigs';
import { useClickOutside } from '@/shared/hooks';
import { useTranslations } from 'next-intl';
import dynamic from 'next/dynamic';
import ImportModal from '@/features/intake-form/components/ImportModal';
import { useImportFileConfigs } from '@/features/intake-form/hooks/useImportFileConfigs';
// RPCMS: the staged CSV import. See refugee-registry/ui/README.md.
import { toast } from 'react-toastify';
import { importApi } from '@/features/rpcms-import/api';

/*
 * PATCHED COPY (RPCMS). Upstream registry-platform file at commit 1c042e2.
 * Every RPCMS line is marked `RPCMS:`.
 *
 * "Import from file" under Create new submission lists the rows of
 * g2p_registry_import_file_configurations, and each one opens the platform's
 * ImportModal - which hands the file to import_file_process_worker. RPCMS has
 * no such row and wants none: that worker ingests each row with no pre-check
 * and fails the whole file on the first bad one. So the refugee household
 * register gets its own two entries in that same list, pointing at the staged
 * import instead.
 */

// RPCMS: matched the way RegisterContext matches the route - on the register
// mnemonic, case-insensitively.
const RPCMS_HOUSEHOLD_REGISTER = 'refugeehousehold';

const VpVerificationModal = dynamic(
    () => import('@/features/verifiable-credentials/components/VpVerificationModal'),
    { ssr: false }
);

type Mechanism = {
    mechanism_id: string;
    mechanism_type: 'INTAKE_FORM' | 'IMPORT_FILE' | 'VERIFIABLE_CREDENTIAL';
    display_key: string;
};

type Props = {
    mechanisms?: any[];
    loading?: boolean;
};

type MechanismMenuProps = {
    mechanisms: Mechanism[];
    loading: boolean;
    onSelectForm: (formId: string) => void;
    onSelectImport: (file: any) => void;
    onSelectVC: (vc: any) => void;
    onSelectRpcmsImport: () => void;   // RPCMS
};

function MechanismMenu({
    mechanisms,
    loading,
    onSelectForm,
    onSelectImport,
    onSelectVC,
    onSelectRpcmsImport,   // RPCMS
}: MechanismMenuProps) {
    const t = useTranslations();
    const { currentRegister } = useRegister();
    const registerId = currentRegister?.register_id;

    // RPCMS: the staged import understands refugee households and nothing else.
    const isRpcmsRegister =
        currentRegister?.register_mnemonic?.toLowerCase() ===
        RPCMS_HOUSEHOLD_REGISTER;

    // RPCMS: rendered inside the IMPORT_FILE section, above whatever the
    // platform has configured, so "Import from file" leads somewhere for this
    // register even though it has no import-file configuration row.
    const rpcmsImportOptions = !isRpcmsRegister
        ? []
        : [
            {
                id: 'rpcms-import-open',
                label: t.has('rpcms_import_open')
                    ? t('rpcms_import_open')
                    : 'Upload and check a CSV',
                onClick: onSelectRpcmsImport,
            },
            {
                id: 'rpcms-import-template',
                label: t.has('rpcms_import_download_template')
                    ? t('rpcms_import_download_template')
                    : 'Download CSV template',
                onClick: () => {
                    void importApi.downloadTemplate().catch(() => {
                        toast.error(
                            t.has('rpcms_import_template_failed')
                                ? t('rpcms_import_template_failed')
                                : 'The template could not be downloaded.',
                        );
                    });
                },
            },
        ];

    const { forms, loading: formsLoading } = useIntakeForms(registerId);
    const { vcOptions, isLoadingVCs } = useVCConfigs();
    const { importFileOptions, isLoadingImportFiles } = useImportFileConfigs();

    const renderSubMenu = (mechanism: Mechanism) => {
        switch (mechanism.mechanism_type) {
            case 'INTAKE_FORM':
                if (formsLoading) {
                    return (
                        <div className="px-4 py-1 text-[16px] text-neutral-first/50">
                            {t('loading')}
                        </div>
                    );
                }

                if (!forms?.length) {
                    return (
                        <div className="px-4 py-1 text-[16px] text-neutral-first/50">
                            {t('no_options_available')}
                        </div>
                    );
                }

                return forms.map((form: any) => {
                    const label = t.has(form.form_mnemonic) ? t(form.form_mnemonic) : form.form_mnemonic;
                    return (
                        <div
                            key={form.form_id}
                            onClick={() => onSelectForm(form.form_id)}
                            className="px-4 py-1 font-medium hover:bg-secondary-second cursor-pointer truncate text-[16px]"
                            title={label}
                        >
                            {label}
                        </div>
                    );
                });

            case 'IMPORT_FILE':
                if (isLoadingImportFiles) {
                    return (
                        <div className="px-4 py-1 text-[16px] text-neutral-first/50">
                            {t('loading')}
                        </div>
                    );
                }

                // RPCMS: "no options" only when there really are none - this
                // register's options do not come from the configuration table.
                if (!importFileOptions?.length && !rpcmsImportOptions.length) {
                    return (
                        <div className="px-4 py-1 text-[16px] text-neutral-first/50">
                            {t('no_options_available')}
                        </div>
                    );
                }

                return [
                    // RPCMS: ours first; the platform's configured imports, if
                    // any are ever added, keep working underneath.
                    ...rpcmsImportOptions.map((option) => (
                        <div
                            key={option.id}
                            onClick={option.onClick}
                            className="px-4 py-1 font-medium hover:bg-secondary-second cursor-pointer text-[16px] truncate"
                            title={option.label}
                        >
                            {option.label}
                        </div>
                    )),
                    ...(importFileOptions ?? []).map((file: any) => {
                        const label = t.has(file.import_file_template_mnemonic)
                            ? t(file.import_file_template_mnemonic)
                            : file.import_file_template_mnemonic;
                        return (
                            <div
                                key={file.import_file_configuration_id}
                                onClick={() => onSelectImport(file)}
                                className="px-4 py-1 font-medium hover:bg-secondary-second cursor-pointer text-[16px] truncate"
                                title={label}
                            >
                                {label}
                            </div>
                        );
                    }),
                ];

            case 'VERIFIABLE_CREDENTIAL':
                if (isLoadingVCs) {
                    return (
                        <div className="px-4 py-1 text-[16px] text-neutral-first/50">
                            {t('loading')}
                        </div>
                    );
                }

                if (!vcOptions?.length) {
                    return (
                        <div className="px-4 py-1 text-[16px] text-neutral-first/50">
                            {t('no_options_available')}
                        </div>
                    );
                }

                return vcOptions.map((vc: any) => {
                    const vcLabel = t.has(vc.vc_mnemonic) ? t(vc.vc_mnemonic) : vc.vc_mnemonic;
                    const dataModelLabel = t.has(vc.data_model_mnemonic)
                        ? t(vc.data_model_mnemonic)
                        : vc.data_model_mnemonic;
                    const formLabel = t.has(vc.intake_form_mnemonic)
                        ? t(vc.intake_form_mnemonic)
                        : vc.intake_form_mnemonic;
                    const label = `${vcLabel} - ${dataModelLabel} - ${formLabel}`;
                    return (
                        <div
                            key={vc.vc_config_id}
                            onClick={() => onSelectVC(vc)}
                            className="px-4 py-1 font-medium hover:bg-secondary-second cursor-pointer text-[16px] truncate"
                            title={label}
                        >
                            {label}
                        </div>
                    );
                });

            default:
                return null;
        }
    };

    if (loading) {
        return (
            <div className="px-4 py-1 text-[16px] text-neutral-first">
                {t('loading')}
            </div>
        );
    }

    // RPCMS: a group with nothing in it is not offered. "Import from verifiable
    // credentials" sat in this menu reading "No options available" on every
    // register, because RPCMS configures no credential - a dead end in the
    // first menu a stakeholder opens. It reappears by itself if one is ever
    // configured; until then there is nothing to choose, so nothing is shown.
    const offered = mechanisms.filter(
        (mechanism) =>
            mechanism.mechanism_type !== 'VERIFIABLE_CREDENTIAL' ||
            isLoadingVCs ||
            Boolean(vcOptions?.length),
    );

    if (!offered.length) {
        return (
            <div className="px-4 py-1 text-[16px] text-neutral-first truncate">
                {t('no_options_available')}
            </div>
        );
    }

    return (
        <>
            {offered.map((mechanism, index) => (
                <div key={mechanism.mechanism_id} className="w-full">
                    <div className="px-4 py-1 text-neutral-first/50 font-medium">
                        {mechanism.display_key}
                    </div>

                    <div className="text-neutral-first">
                        {renderSubMenu(mechanism)}
                    </div>

                    {index !== offered.length - 1 && (
                        <div className="border-b border-primary-second" />
                    )}
                </div>
            ))}
        </>
    );
}

export default function AddNewDropdown({
    mechanisms = [],
    loading = false
}: Props) {
    const router = useRouter();
    const params = useParams<{ type: string }>();
    const registerType = params.type;

    const t = useTranslations();

    const [open, setOpen] = useState(false);
    const [narrowMenu, setNarrowMenu] = useState(false);
    const [menuTop, setMenuTop] = useState(0);
    const buttonRef = useRef<HTMLButtonElement>(null);
    const [showImportModal, setShowImportModal] = useState(false);

    const [selectedVC, setSelectedVC] = useState<any | null>(null);
    const [selectedImportFile, setSelectedImportFile] = useState<any | null>(null);
    const [openVC, setOpenVC] = useState(false);

    const ref = useRef<HTMLDivElement>(null);

    useClickOutside(ref, () => setOpen(false), open);

    const closeAll = () => {
        setOpen(false);
    };

    const handleNavigateForm = (formId: string) => {
        router.push(`/intake-form/${registerType}/new/${formId}`);
        closeAll();
    };

    const handleImport = (file: any) => {
        setSelectedImportFile(file);
        setShowImportModal(true);
        closeAll();
    };

    const handleVCSelect = (vc: any) => {
        setSelectedVC(vc);
        setOpenVC(true);
        closeAll();
    };

    // RPCMS: a screen, not a modal. The staged import is a thing an officer
    // comes back to - the ProGres pass is resumable and a batch outlives the
    // dialog it was uploaded in.
    const handleRpcmsImport = () => {
        router.push('/rpcms-import');
        closeAll();
    };

    return (
        <>
            <div ref={ref} className="relative z-21 min-w-0 max-w-full">
                <button
                    ref={buttonRef}
                    onClick={() => {
                        if (!open && buttonRef.current) {
                            const narrow = window.matchMedia('(max-width: 639px)').matches;
                            setNarrowMenu(narrow);
                            if (narrow) {
                                setMenuTop(buttonRef.current.getBoundingClientRect().bottom + 4);
                            }
                        }
                        setOpen((prev) => !prev);
                    }}
                    disabled={loading}
                    className="flex h-8.5 max-w-full items-center gap-2 rounded-[10px] bg-primary-first px-4 sm:px-6"
                    title={t('create_new_submission')}
                >
                    <span className="min-w-0 truncate whitespace-nowrap text-[16px] font-medium text-neutral-first" title={t('create_new_submission')}>
                        {t('create_new_submission')}
                    </span>
                    <span className="text-[20px] font-bold text-neutral-first leading-none">
                        +
                    </span>
                </button>

                {open && (
                    <div
                        className={
                            narrowMenu
                                ? 'fixed inset-x-3 z-[60] max-h-[70vh] overflow-y-auto rounded-[10px] border border-primary-second bg-neutral-second'
                                : 'absolute right-0 top-full z-50 mt-1 w-[min(25rem,calc(100vw-1.5rem))] overflow-hidden rounded-[10px] border border-primary-second bg-neutral-second'
                        }
                        style={narrowMenu ? { top: menuTop } : undefined}
                    >
                        <MechanismMenu
                            mechanisms={mechanisms}
                            loading={loading}
                            onSelectForm={handleNavigateForm}
                            onSelectImport={handleImport}
                            onSelectVC={handleVCSelect}
                            onSelectRpcmsImport={handleRpcmsImport}   // RPCMS
                        />
                    </div>
                )}
            </div>

            {openVC && selectedVC && (
                <VpVerificationModal
                    vc={selectedVC}
                    onClose={() => {
                        setOpenVC(false);
                        setSelectedVC(null);
                    }}
                />
            )}

            {showImportModal && (
                <ImportModal
                    onClose={() => setShowImportModal(false)}
                    importFileConfig={selectedImportFile}
                />
            )}
        </>
    );
}
