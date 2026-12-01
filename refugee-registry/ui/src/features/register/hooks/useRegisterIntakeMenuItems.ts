/*
 * PATCHED COPY (RPCMS). Upstream registry-platform file at commit 1c042e2,
 * with RPCMS entries added inside "Import from file" and one extra group,
 * "Assign households" - every RPCMS line is marked `RPCMS:`. See
 * refugee-registry/ui/README.md.
 */
import { useMemo, useState } from 'react';
// RPCMS: the staged CSV import lives in the extension, not in this UI's API.
import { toast } from 'react-toastify';
import { importApi } from '@/features/rpcms-import/api';
import { useTranslations } from 'next-intl';
import { useRouter } from '@/i18n/navigation';
import { useRegister } from '@/context/RegisterContext';
import { useRbac } from '@/context/RbacContext';
import { useIntakeForms } from '@/features/intake-form/hooks/useIntakeForms';
import { useImportFileConfigs } from '@/features/intake-form/hooks/useImportFileConfigs';
import { useVCConfigs } from '@/features/register/hooks/useVCConfigs';
import { INTAKE_FORM_ACTIONS } from '@/features/shared/permissions';

export type RegisterIntakeMenuIconKey =
    | 'formSubmissions'
    | 'intakeForms'
    | 'importFile'
    | 'importVc';

// RPCMS: the staged import understands refugee households and nothing else, so
// the group is only offered on that register. Matched the way RegisterContext
// matches the route: on the register mnemonic, case-insensitively.
const RPCMS_HOUSEHOLD_REGISTER = 'refugeehousehold';

export interface RegisterIntakeMenuOption {
    id: string;
    label: string;
    disabled?: boolean;
    onClick?: () => void;
}

export interface RegisterIntakeMenuGroup {
    id: string;
    label: string;
    iconKey: RegisterIntakeMenuIconKey;
    onClick?: () => void;
    children?: RegisterIntakeMenuOption[];
}

function optionChildren(
    groupId: string,
    loading: boolean,
    items: RegisterIntakeMenuOption[],
    t: ReturnType<typeof useTranslations>,
): RegisterIntakeMenuOption[] {
    if (loading) {
        return [{
            id: `${groupId}-loading`,
            label: t.has('loading') ? t('loading') : 'Loading',
            disabled: true,
        }];
    }

    if (items.length === 0) {
        return [{
            id: `${groupId}-empty`,
            label: t.has('no_options_available')
                ? t('no_options_available')
                : 'No options available',
            disabled: true,
        }];
    }

    return items;
}

export function useRegisterIntakeMenuItems(registerType?: string) {
    const t = useTranslations();
    const router = useRouter();
    const { can } = useRbac();
    const { currentRegister } = useRegister();
    const registerId = currentRegister?.register_id;
    const { forms, loading: formsLoading } = useIntakeForms(registerId);
    const { importFileOptions, isLoadingImportFiles } = useImportFileConfigs();
    const { vcOptions, isLoadingVCs } = useVCConfigs();

    const [selectedImportFile, setSelectedImportFile] = useState<unknown | null>(null);
    const [showImportModal, setShowImportModal] = useState(false);
    const [selectedVC, setSelectedVC] = useState<unknown | null>(null);
    const [openVC, setOpenVC] = useState(false);

    const groups = useMemo<RegisterIntakeMenuGroup[]>(() => {
        if (!registerType) return [];

        const menuGroups: RegisterIntakeMenuGroup[] = [];

        if (can(INTAKE_FORM_ACTIONS.view)) {
            menuGroups.push({
                id: 'form-submissions',
                label: t.has('form_submissions') ? t('form_submissions') : 'Form Submissions',
                iconKey: 'formSubmissions',
                onClick: () => router.push(`/intake-form/${registerType}`),
            });
        }

        if (can(INTAKE_FORM_ACTIONS.edit)) {
            menuGroups.push({
                id: 'intake-forms',
                label: t.has('intake_forms') ? t('intake_forms') : 'Intake Forms',
                iconKey: 'intakeForms',
                children: optionChildren(
                    'intake-forms',
                    formsLoading,
                    forms.map((form) => ({
                        id: form.form_id,
                        label: t.has(form.form_mnemonic) ? t(form.form_mnemonic) : form.form_mnemonic,
                        onClick: () =>
                            router.push(`/intake-form/${registerType}/new/${form.form_id}`),
                    })),
                    t,
                ),
            });

            // RPCMS: the staged import IS this register's "import from file",
            // so it belongs INSIDE that group rather than in one of its own -
            // the same two entries the Create new submission dropdown shows.
            // The platform's own configured imports, if a row is ever added,
            // keep working underneath; they drive import_file_process_worker,
            // which is not what RPCMS needs (see bulk_import/service.py).
            // RPCMS: the refugee household register, and only it.
            const isRpcmsRegister =
                currentRegister?.register_mnemonic?.toLowerCase() ===
                RPCMS_HOUSEHOLD_REGISTER;
            const rpcmsImportOptions: RegisterIntakeMenuOption[] = !isRpcmsRegister
                    ? []
                    : [
                        {
                            id: 'rpcms-import-open',
                            label: t.has('rpcms_import_open')
                                ? t('rpcms_import_open')
                                : 'Upload and check a CSV',
                            onClick: () => router.push('/rpcms-import'),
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

            menuGroups.push({
                id: 'import-file',
                label: t.has('import_from_file') ? t('import_from_file') : 'Import from file',
                iconKey: 'importFile',
                children: optionChildren(
                    'import-file',
                    isLoadingImportFiles,
                    [
                        ...rpcmsImportOptions,   // RPCMS
                        ...importFileOptions.map((file) => ({
                            id: file.import_file_configuration_id,
                            label: t.has(file.import_file_template_mnemonic)
                                ? t(file.import_file_template_mnemonic)
                                : file.import_file_template_mnemonic,
                            onClick: () => {
                                setSelectedImportFile(file);
                                setShowImportModal(true);
                            },
                        })),
                    ],
                    t,
                ),
            });

            // RPCMS: the two assignment screens. They are not an import and
            // not a submission: they are what OPM does to households that are
            // already in the register, so they get a group of their own rather
            // than sitting under "Import from file".
            if (isRpcmsRegister) {
                menuGroups.push({
                    id: 'rpcms-assign',
                    label: t.has('rpcms_assign_title')
                        ? t('rpcms_assign_title')
                        : 'Assign households',
                    iconKey: 'formSubmissions',
                    children: [
                        {
                            id: 'rpcms-assign-partner',
                            label: t.has('rpcms_assign_to_partner')
                                ? t('rpcms_assign_to_partner')
                                : 'To a partner',
                            onClick: () => router.push('/rpcms-assign/partner'),
                        },
                        {
                            id: 'rpcms-assign-programme',
                            label: t.has('rpcms_assign_to_programme')
                                ? t('rpcms_assign_to_programme')
                                : 'To a programme',
                            onClick: () => router.push('/rpcms-assign/programme'),
                        },
                    ],
                });
            }

            // RPCMS: offered only when there is something in it. With no
            // credential configured - which is RPCMS's case - the group was a
            // permanent "No options available" (see AddNewDropdown.tsx).
            const vcList = Array.isArray(vcOptions) ? vcOptions : [];
            if (isLoadingVCs || vcList.length) menuGroups.push({
                id: 'import-vc',
                label: t.has('import_from_vc')
                    ? t('import_from_vc')
                    : 'Import from verifiable credentials',
                iconKey: 'importVc',
                children: optionChildren(
                    'import-vc',
                    isLoadingVCs,
                    vcList.map((vc: {
                        vc_config_id: string;
                        vc_mnemonic?: string;
                        data_model_mnemonic?: string;
                        intake_form_mnemonic?: string;
                    }) => {
                        const vcLabel = vc.vc_mnemonic && t.has(vc.vc_mnemonic)
                            ? t(vc.vc_mnemonic)
                            : vc.vc_mnemonic;
                        const dataModelLabel = vc.data_model_mnemonic && t.has(vc.data_model_mnemonic)
                            ? t(vc.data_model_mnemonic)
                            : vc.data_model_mnemonic;
                        const formLabel = vc.intake_form_mnemonic && t.has(vc.intake_form_mnemonic)
                            ? t(vc.intake_form_mnemonic)
                            : vc.intake_form_mnemonic;
                        return {
                            id: vc.vc_config_id,
                            label: `${vcLabel} - ${dataModelLabel} - ${formLabel}`,
                            onClick: () => {
                                setSelectedVC(vc);
                                setOpenVC(true);
                            },
                        };
                    }),
                    t,
                ),
            });
        }

        return menuGroups;
    }, [
        can,
        currentRegister,   // RPCMS: the import group is per register
        forms,
        formsLoading,
        importFileOptions,
        isLoadingImportFiles,
        isLoadingVCs,
        registerType,
        router,
        t,
        vcOptions,
    ]);

    return {
        groups,
        selectedImportFile,
        showImportModal,
        closeImportModal: () => {
            setShowImportModal(false);
            setSelectedImportFile(null);
        },
        selectedVC,
        openVC,
        closeVC: () => {
            setOpenVC(false);
            setSelectedVC(null);
        },
    };
}
