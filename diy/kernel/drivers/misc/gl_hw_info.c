// SPDX-License-Identifier: GPL-2.0-only
/*
 * Clean-room GL.iNet hardware/factory-data procfs driver (gl_hw_info)
 * for Linux 4.19 (Rockchip RV1126 / GL-RM1 Comet).
 *
 * Derived solely from black-box analysis of Device Tree bindings and
 * userspace/procfs interface contracts documented in:
 *   docs/diy/gl-hw-info-spec.md
 *   results/kernel_drivers.toml
 *
 * Integration into gl-inet/kernel-4.19:
 *   1. Copy to drivers/misc/gl_hw_info.c
 *   2. Add to drivers/misc/Kconfig:
 *        config GL_HW_INFO
 *            bool "GL.iNet hardware info procfs driver"
 *            depends on OF && PROC_FS
 *            default y
 *   3. Add to drivers/misc/Makefile:
 *        obj-$(CONFIG_GL_HW_INFO) += gl_hw_info.o
 */

#include <linux/blkdev.h>
#include <linux/ctype.h>
#include <linux/fs.h>
#include <linux/init.h>
#include <linux/kernel.h>
#include <linux/module.h>
#include <linux/mount.h>
#include <linux/mtd/mtd.h>
#include <linux/of.h>
#include <linux/pagemap.h>
#include <linux/platform_device.h>
#include <linux/proc_fs.h>
#include <linux/seq_file.h>
#include <linux/slab.h>
#include <linux/string.h>

#define GL_HW_PROC_DIR		"gl-hw-info"
#define GL_HW_TOKEN_COUNT	5
#define GL_HW_TOKEN_LEN		32
#define GL_HW_CERT_MAX_LEN	4096
#define GL_HW_PRIVKEY_MARKER	"-----BEGIN PRIVATE KEY-----"

struct gl_hw_factory_state {
	char mac_str[18];
	char ddns[8];
	char sn[17];
	char sn_bak[17];
	char tokens[GL_HW_TOKEN_COUNT][GL_HW_TOKEN_LEN + 1];
	char cert_buf[GL_HW_CERT_MAX_LEN + 2];
	char *key_ptr;
	char country[4];
	char submodel[17];
	char fw_type[4];
	char flash_size_str[32];
};

static struct proc_dir_entry *gl_hw_proc_root;
static struct gl_hw_factory_state gl_hw_state;

static int gl_hw_proc_show(struct seq_file *m, void *v)
{
	const char *val = m->private;

	seq_printf(m, "%s\n", val ? val : "");
	return 0;
}

static int gl_hw_proc_open(struct inode *inode, struct file *file)
{
	return single_open(file, gl_hw_proc_show, PDE_DATA(inode));
}

static const struct file_operations gl_hw_proc_fops = {
	.owner   = THIS_MODULE,
	.open    = gl_hw_proc_open,
	.read    = seq_read,
	.llseek  = seq_lseek,
	.release = single_release,
};

static void gl_hw_create_proc(const char *name, const char *value)
{
	if (!gl_hw_proc_root || !name || !value)
		return;
	proc_create_data(name, 0444, gl_hw_proc_root, &gl_hw_proc_fops,
			 (void *)value);
}

static int gl_hw_read_blkdev(const char *dev_path, loff_t offset,
			     u8 *dst, size_t len)
{
	struct block_device *bdev;
	struct address_space *mapping;
	pgoff_t index;
	unsigned int pg_off;
	size_t remaining = len;
	int ret = 0;

	bdev = blkdev_get_by_path(dev_path, FMODE_READ, NULL);
	if (IS_ERR(bdev)) {
		dev_t devt = name_to_dev_t(dev_path);

		if (!devt)
			return -ENODEV;
		bdev = blkdev_get_by_dev(devt, FMODE_READ, NULL);
		if (IS_ERR(bdev))
			return PTR_ERR(bdev);
	}

	mapping = bdev->bd_inode->i_mapping;
	index = offset >> PAGE_SHIFT;
	pg_off = offset & (PAGE_SIZE - 1);

	while (remaining > 0) {
		struct page *page;
		size_t chunk = min_t(size_t, remaining, PAGE_SIZE - pg_off);
		void *kaddr;

		page = read_cache_page(mapping, index, NULL, NULL);
		if (IS_ERR(page)) {
			ret = PTR_ERR(page);
			break;
		}
		kaddr = page_address(page);
		memcpy(dst, (u8 *)kaddr + pg_off, chunk);
		put_page(page);

		dst += chunk;
		remaining -= chunk;
		index++;
		pg_off = 0;
	}

	blkdev_put(bdev, FMODE_READ);
	return ret;
}

static int gl_hw_read_mtd(const char *mtd_name, loff_t offset,
			  u8 *dst, size_t len)
{
	struct mtd_info *mtd;
	size_t retlen = 0;
	int ret;

	mtd = get_mtd_device_nm(mtd_name);
	if (IS_ERR(mtd))
		return PTR_ERR(mtd);

	ret = mtd_read(mtd, offset, len, &retlen, dst);
	put_mtd_device(mtd);
	if (ret)
		return ret;
	return (retlen == len) ? 0 : -EIO;
}

static int gl_hw_parse_value(const struct device_node *np, const char *prop,
			     u8 *dst, size_t len)
{
	const char *dev_name = NULL;
	const char *off_str = NULL;
	unsigned long offset = 0;

	if (of_property_read_string_index(np, prop, 0, &dev_name) < 0)
		return -ENOENT;

	if (of_property_read_string_index(np, prop, 1, &off_str) == 0 &&
	    off_str) {
		if (kstrtoul(off_str, 0, &offset) < 0)
			offset = 0;
	}

	if (strncmp(dev_name, "/dev/mmc", 8) == 0)
		return gl_hw_read_blkdev(dev_name, offset, dst, len);

	return gl_hw_read_mtd(dev_name, offset, dst, len);
}

static bool gl_hw_is_all_ff(const u8 *buf, size_t len)
{
	size_t i;

	for (i = 0; i < len; i++) {
		if (buf[i] != 0xff)
			return false;
	}
	return len > 0;
}

static void gl_hw_make_token(const struct device_node *np,
			     const char *prop, unsigned int slot)
{
	char *buf = gl_hw_state.tokens[slot];
	size_t slen;

	memset(buf, 0, GL_HW_TOKEN_LEN + 1);
	if (gl_hw_parse_value(np, prop, (u8 *)buf, GL_HW_TOKEN_LEN) != 0)
		return;

	slen = strnlen(buf, GL_HW_TOKEN_LEN);
	if (slen == 0)
		return;

	if (gl_hw_is_all_ff((const u8 *)buf, slen))
		memset(buf, 0, GL_HW_TOKEN_LEN + 1);

	gl_hw_create_proc(prop, buf);
}

static const char *gl_hw_validate_country(const u8 raw[2])
{
	if (raw[0] == '0' && raw[1] == '0') {
		gl_hw_state.country[0] = '0';
		gl_hw_state.country[1] = '0';
		gl_hw_state.country[2] = '\0';
		return gl_hw_state.country;
	}

	if (isupper(raw[0]) && isupper(raw[1])) {
		gl_hw_state.country[0] = raw[0];
		gl_hw_state.country[1] = raw[1];
		gl_hw_state.country[2] = '\0';
		return gl_hw_state.country;
	}

	return "";
}

static void gl_hw_make_factory_data(const struct device_node *np)
{
	static const char *const token_names[GL_HW_TOKEN_COUNT] = {
		"device_token",
		"dev_token",
		"test_token",
		"device_token2",
		"custom_token",
	};
	u8 mac[6];
	u8 country_raw[2] = { 0, 0 };
	u8 fw_raw[2] = { 0, 0 };
	char *privkey;
	unsigned int i;

	if (gl_hw_parse_value(np, "device_mac", mac, sizeof(mac)) == 0) {
		bool is_zero = !(mac[0] | mac[1] | mac[2] |
				 mac[3] | mac[4] | mac[5]);
		if (!(mac[0] & 0x01) && !is_zero) {
			snprintf(gl_hw_state.mac_str,
				 sizeof(gl_hw_state.mac_str), "%pM", mac);
			gl_hw_create_proc("device_mac", gl_hw_state.mac_str);
		}
	}

	if (gl_hw_parse_value(np, "device_ddns",
			      (u8 *)gl_hw_state.ddns, 7) == 0 &&
	    gl_hw_state.ddns[0] != '\0') {
		gl_hw_state.ddns[7] = '\0';
		gl_hw_create_proc("device_ddns", gl_hw_state.ddns);
	}

	if (gl_hw_parse_value(np, "device_sn",
			      (u8 *)gl_hw_state.sn, 16) == 0 &&
	    gl_hw_state.sn[0] != '\0') {
		gl_hw_state.sn[16] = '\0';
		gl_hw_create_proc("device_sn", gl_hw_state.sn);
	}

	if (gl_hw_parse_value(np, "device_sn_bak",
			      (u8 *)gl_hw_state.sn_bak, 16) == 0 &&
	    gl_hw_state.sn_bak[0] != '\0') {
		gl_hw_state.sn_bak[16] = '\0';
		gl_hw_create_proc("device_sn_bak", gl_hw_state.sn_bak);
	}

	for (i = 0; i < GL_HW_TOKEN_COUNT; i++)
		gl_hw_make_token(np, token_names[i], i);

	memset(gl_hw_state.cert_buf, 0, sizeof(gl_hw_state.cert_buf));
	if (gl_hw_parse_value(np, "device_cert",
			      (u8 *)gl_hw_state.cert_buf,
			      GL_HW_CERT_MAX_LEN) == 0) {
		privkey = strstr(gl_hw_state.cert_buf, GL_HW_PRIVKEY_MARKER);
		if (privkey) {
			size_t klen = strlen(privkey);

			if (klen > 0 && privkey[klen - 1] == '\n')
				privkey[klen - 1] = '\0';
			/* Shift key by 1 byte so cert and key are both NUL-terminated */
			memmove(privkey + 1, privkey, klen + 1);
			if (privkey > gl_hw_state.cert_buf &&
			    privkey[-1] == '\n')
				privkey[-1] = '\0';
			privkey[0] = '\0';
			gl_hw_state.key_ptr = privkey + 1;

			gl_hw_create_proc("device_cert", gl_hw_state.cert_buf);
			gl_hw_create_proc("device_key", gl_hw_state.key_ptr);
		}
	}

	if (gl_hw_parse_value(np, "country_code", country_raw, 2) == 0)
		gl_hw_create_proc("country_code",
				  gl_hw_validate_country(country_raw));

	memset(gl_hw_state.submodel, 0, sizeof(gl_hw_state.submodel));
	if (gl_hw_parse_value(np, "device_submodel",
			      (u8 *)gl_hw_state.submodel, 16) == 0) {
		size_t slen = strnlen(gl_hw_state.submodel, 16);

		gl_hw_state.submodel[slen] = '\0';
		gl_hw_create_proc("device_submodel", gl_hw_state.submodel);
	}

	if (gl_hw_parse_value(np, "firmware_type", fw_raw, 2) == 0) {
		if (fw_raw[0] == '2' && fw_raw[1] == 'b')
			strscpy(gl_hw_state.fw_type, "2b",
				sizeof(gl_hw_state.fw_type));
		else
			strscpy(gl_hw_state.fw_type, "2c",
				sizeof(gl_hw_state.fw_type));
		gl_hw_create_proc("firmware_type", gl_hw_state.fw_type);
	}
}

static bool gl_hw_skip_prop(const char *name)
{
	return strcmp(name, "name") == 0 ||
	       strcmp(name, "compatible") == 0 ||
	       strcmp(name, "#address-cells") == 0 ||
	       strcmp(name, "#size-cells") == 0 ||
	       strcmp(name, "flash_size") == 0;
}

static int gl_hw_info_probe(struct platform_device *pdev)
{
	struct device_node *np = pdev->dev.of_node;
	struct device_node *factory_np;
	struct property *pp;
	u32 flash_size = 0;

	factory_np = of_find_node_by_name(NULL, "factory_data");
	if (factory_np) {
		gl_hw_make_factory_data(factory_np);
		of_node_put(factory_np);
	}

	if (of_property_read_u32(np, "flash_size", &flash_size) == 0) {
		snprintf(gl_hw_state.flash_size_str,
			 sizeof(gl_hw_state.flash_size_str),
			 "%u MiB", flash_size);
		gl_hw_create_proc("flash_size", gl_hw_state.flash_size_str);
	}

	for_each_property_of_node(np, pp) {
		if (gl_hw_skip_prop(pp->name))
			continue;

		if (!pp->value || pp->length <= 0) {
			gl_hw_create_proc(pp->name, "True");
			continue;
		}

		if (strnlen(pp->value, pp->length) < (size_t)pp->length)
			gl_hw_create_proc(pp->name, pp->value);
		else
			gl_hw_create_proc(pp->name, "True");
	}

	pr_info("install gl_hw_info\n");
	return 0;
}

static int gl_hw_info_remove(struct platform_device *pdev)
{
	pr_info("remove gl_hw_info\n");
	return 0;
}

static const struct of_device_id gl_hw_info_of_match[] = {
	{ .compatible = "gl-hw-info" },
	{ /* sentinel */ }
};
MODULE_DEVICE_TABLE(of, gl_hw_info_of_match);

static struct platform_driver gl_hw_info_driver = {
	.probe  = gl_hw_info_probe,
	.remove = gl_hw_info_remove,
	.driver = {
		.name           = "gl-hw-info",
		.of_match_table = gl_hw_info_of_match,
	},
};

static int __init gl_hw_info_init(void)
{
	int ret;

	gl_hw_proc_root = proc_mkdir(GL_HW_PROC_DIR, NULL);
	if (!gl_hw_proc_root)
		return -ENOMEM;

	ret = platform_driver_register(&gl_hw_info_driver);
	if (ret) {
		proc_remove(gl_hw_proc_root);
		gl_hw_proc_root = NULL;
		return ret;
	}
	return 0;
}

static void __exit gl_hw_info_exit(void)
{
	platform_driver_unregister(&gl_hw_info_driver);
	if (gl_hw_proc_root) {
		proc_remove(gl_hw_proc_root);
		gl_hw_proc_root = NULL;
	}
}

module_init(gl_hw_info_init);
module_exit(gl_hw_info_exit);

MODULE_LICENSE("GPL v2");
MODULE_DESCRIPTION("Clean-room GL.iNet hardware/factory info procfs driver");
