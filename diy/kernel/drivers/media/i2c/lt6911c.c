// SPDX-License-Identifier: GPL-2.0-only
/*
 * Clean-room Lontium LT6911C HDMI-to-MIPI-CSI2 V4L2 subdev driver
 * for Linux 4.19 (Rockchip RV1126 / GL-RM1 Comet).
 *
 * Derived strictly from black-box analysis of Device Tree bindings,
 * sysfs attributes, V4L2 modes, and I2C register sequences documented in:
 *   docs/diy/lt6911c-spec.md
 *   results/kernel_drivers.toml
 *
 * Integration into gl-inet/kernel-4.19:
 *   1. Copy to drivers/media/i2c/lt6911c.c
 *   2. Add to drivers/media/i2c/Kconfig:
 *        config VIDEO_LT6911C
 *            tristate "Lontium LT6911C HDMI-to-MIPI-CSI2 bridge (GL-RM1)"
 *            depends on VIDEO_V4L2 && I2C && VIDEO_V4L2_SUBDEV_API
 *            default y
 *   3. Add to drivers/media/i2c/Makefile:
 *        obj-$(CONFIG_VIDEO_LT6911C) += lt6911c.o
 */

#include <linux/clk.h>
#include <linux/delay.h>
#include <linux/device.h>
#include <linux/gpio/consumer.h>
#include <linux/i2c.h>
#include <linux/interrupt.h>
#include <linux/module.h>
#include <linux/mutex.h>
#include <linux/of.h>
#include <linux/pinctrl/consumer.h>
#include <linux/pm_runtime.h>
#include <linux/regulator/consumer.h>
#include <linux/rk-camera-module.h>
#include <linux/version.h>
#include <linux/workqueue.h>
#include <media/media-entity.h>
#include <media/v4l2-async.h>
#include <media/v4l2-ctrls.h>
#include <media/v4l2-subdev.h>

#define DRIVER_VERSION			KERNEL_VERSION(1, 0, 1)
#define LT6911C_NAME			"lt6911c"
#define LT6911C_XVCLK_FREQ		24000000
#define LT6911C_LINK_FREQ		400000000
#define LT6911C_PIXEL_RATE		300000000
#define LT6911C_CHIP_ID_EXPECTED	0x1605

/* Paged 16-bit I2C registers (bank written to 0xFF, offset = reg & 0xFF) */
#define REG_BANK_SELECT			0xFF
#define REG_I2C_ENABLE			0x80EE
#define REG_CHIP_ID_H			0xA000
#define REG_CHIP_ID_L			0xA001
#define REG_AUDIO_CLK_BANK		0xA034
#define REG_PCLK_B0			0xB8B1
#define REG_PCLK_B1			0xB8B2
#define REG_PCLK_B2			0xB8B3
#define REG_AUDIO_PRESENT		0xD155
#define REG_AUDIO_MUTE			0xD157
#define REG_AUDIO_REAL			0xD1F1
#define REG_SIGNAL_STATUS		0xD211
#define REG_TIMING_CTRL			0xD283
#define REG_HSYNC_POL			0xD286
#define REG_VSYNC_POL			0xD287
#define REG_VFP_L			0xD288
#define REG_HTOTAL_H			0xD289
#define REG_HTOTAL_L			0xD28A
#define REG_HACTIVE_H			0xD28B
#define REG_HACTIVE_L			0xD28C
#define REG_HBP_H			0xD294
#define REG_HBP_L			0xD295
#define REG_VACTIVE_H			0xD296
#define REG_VACTIVE_L			0xD297
#define REG_VBP_H			0xD298
#define REG_VBP_L			0xD299
#define REG_VSYNC_H			0xD29C
#define REG_VSYNC_L			0xD29D
#define REG_VTOTAL_H			0xD29E
#define REG_VTOTAL_L			0xD29F

#define LT6911C_NUM_SUPPLIES		3

static const char *const lt6911c_supply_names[LT6911C_NUM_SUPPLIES] = {
	"avdd",
	"dovdd",
	"dvdd",
};

static const s64 lt6911c_link_freq_items[] = {
	LT6911C_LINK_FREQ,
};

struct lt6911c_mode {
	u32 width;
	u32 height;
	struct v4l2_fract max_fps;
	u32 hts_def;
	u32 vts_def;
	u32 hdr_mode;
};

/* Recovered from vmlinux supported_modes[] (results/kernel_drivers.toml) */
static const struct lt6911c_mode supported_modes[] = {
	{
		.width    = 3840,
		.height   = 2160,
		.max_fps  = { .numerator = 10000, .denominator = 300000 },
		.hts_def  = 4400,
		.vts_def  = 2250,
		.hdr_mode = NO_HDR,
	},
	{
		.width    = 2560,
		.height   = 1440,
		.max_fps  = { .numerator = 10000, .denominator = 600000 },
		.hts_def  = 3300,
		.vts_def  = 1500,
		.hdr_mode = NO_HDR,
	},
	{
		.width    = 1920,
		.height   = 1080,
		.max_fps  = { .numerator = 10000, .denominator = 600000 },
		.hts_def  = 2200,
		.vts_def  = 1125,
		.hdr_mode = NO_HDR,
	},
	{
		.width    = 1280,
		.height   = 720,
		.max_fps  = { .numerator = 10000, .denominator = 600000 },
		.hts_def  = 1650,
		.vts_def  = 750,
		.hdr_mode = NO_HDR,
	},
	{
		.width    = 720,
		.height   = 576,
		.max_fps  = { .numerator = 10000, .denominator = 500000 },
		.hts_def  = 864,
		.vts_def  = 625,
		.hdr_mode = NO_HDR,
	},
	{
		.width    = 720,
		.height   = 480,
		.max_fps  = { .numerator = 10000, .denominator = 600000 },
		.hts_def  = 858,
		.vts_def  = 525,
		.hdr_mode = NO_HDR,
	},
};

struct lt6911c {
	struct i2c_client *client;
	struct clk *xvclk;
	struct gpio_desc *reset_gpio;
	struct gpio_desc *pwdn_gpio;
	struct gpio_desc *res_gpio;
	struct gpio_desc *hotplug_gpio;
	struct regulator_bulk_data supplies[LT6911C_NUM_SUPPLIES];
	struct pinctrl *pinctrl;
	struct pinctrl_state *pins_default;
	struct pinctrl_state *pins_sleep;

	struct v4l2_subdev subdev;
	struct media_pad pad;
	struct v4l2_ctrl_handler ctrl_handler;
	struct v4l2_ctrl *link_freq;
	struct v4l2_ctrl *pixel_rate;

	struct mutex mutex;
	struct delayed_work res_work;
	int res_irq;
	bool streaming;
	bool power_on;

	u32 module_index;
	const char *module_facing;
	const char *module_name;
	const char *len_name;

	const struct lt6911c_mode *cur_mode;
	u32 detected_width;
	u32 detected_height;
	u32 detected_fps;
	u32 htotal;
	u32 vtotal;
	bool signal_locked;

	u8 fw_version[5];
	u32 audio_sampling_rate;
	bool audio_present;
	bool audio_mute;
	int conversion_gain;
};

static inline struct lt6911c *to_lt6911c(struct v4l2_subdev *sd)
{
	return container_of(sd, struct lt6911c, subdev);
}

static int lt6911c_i2c_select_bank(struct i2c_client *client, u8 bank)
{
	u8 buf[2] = { REG_BANK_SELECT, bank };
	struct i2c_msg msg = {
		.addr  = client->addr,
		.flags = 0,
		.len   = sizeof(buf),
		.buf   = buf,
	};
	int ret = i2c_transfer(client->adapter, &msg, 1);

	return (ret == 1) ? 0 : -EIO;
}

static int lt6911c_i2c_wr(struct i2c_client *client, u16 reg, u8 val)
{
	u8 buf[2] = { reg & 0xFF, val };
	struct i2c_msg msg = {
		.addr  = client->addr,
		.flags = 0,
		.len   = sizeof(buf),
		.buf   = buf,
	};
	int ret;

	ret = lt6911c_i2c_select_bank(client, reg >> 8);
	if (ret)
		return ret;

	ret = i2c_transfer(client->adapter, &msg, 1);
	return (ret == 1) ? 0 : -EIO;
}

static int lt6911c_i2c_rd(struct i2c_client *client, u16 reg, u8 *val)
{
	u8 reg_lo = reg & 0xFF;
	struct i2c_msg msgs[2] = {
		{
			.addr  = client->addr,
			.flags = 0,
			.len   = 1,
			.buf   = &reg_lo,
		},
		{
			.addr  = client->addr,
			.flags = I2C_M_RD,
			.len   = 1,
			.buf   = val,
		},
	};
	int ret;

	ret = lt6911c_i2c_select_bank(client, reg >> 8);
	if (ret)
		return ret;

	ret = i2c_transfer(client->adapter, msgs, 2);
	return (ret == 2) ? 0 : -EIO;
}

static int lt6911c_i2c_rd16(struct i2c_client *client, u16 reg_h, u16 reg_l,
			    u16 *out)
{
	u8 hi = 0, lo = 0;
	int ret;

	ret = lt6911c_i2c_rd(client, reg_h, &hi);
	if (ret)
		return ret;
	ret = lt6911c_i2c_rd(client, reg_l, &lo);
	if (ret)
		return ret;
	*out = ((u16)hi << 8) | lo;
	return 0;
}

static void lt6911c_reset(struct lt6911c *lt)
{
	if (!lt->reset_gpio)
		return;
	gpiod_set_value_cansleep(lt->reset_gpio, 1);
	msleep(20);
	gpiod_set_value_cansleep(lt->reset_gpio, 0);
	usleep_range(20000, 25000);
}

static const struct lt6911c_mode *lt6911c_match_mode(u32 width, u32 height)
{
	unsigned int i;

	for (i = 0; i < ARRAY_SIZE(supported_modes); i++) {
		if (supported_modes[i].width == width &&
		    supported_modes[i].height == height)
			return &supported_modes[i];
	}
	return &supported_modes[2]; /* 1920x1080 fallback */
}

static int lt6911c_get_timing(struct lt6911c *lt)
{
	struct i2c_client *client = lt->client;
	u8 sig = 0, b0 = 0, b1 = 0, b2 = 0;
	u8 audio_pres = 0, audio_mute = 0, audio_real = 0;
	u16 htotal = 0, vtotal = 0, hactive = 0, vactive = 0;
	u32 pclk_khz, fps = 0;
	int ret;

	ret = lt6911c_i2c_wr(client, REG_I2C_ENABLE, 0x01);
	if (ret)
		return ret;

	ret = lt6911c_i2c_rd(client, REG_SIGNAL_STATUS, &sig);
	if (ret)
		goto out_release;

	dev_dbg(&client->dev, "0xD211 is %x\n", sig);

	/* Select clock/audio measurement bank and read 24-bit pixel clock */
	lt6911c_i2c_wr(client, REG_AUDIO_CLK_BANK, 0x21);
	lt6911c_i2c_rd(client, REG_PCLK_B0, &b0);
	lt6911c_i2c_rd(client, REG_PCLK_B1, &b1);
	lt6911c_i2c_rd(client, REG_PCLK_B2, &b2);
	pclk_khz = (((u32)(b0 & 0x0F) << 16) | ((u32)b1 << 8) | b2);

	/* Latch video timing counters */
	lt6911c_i2c_wr(client, REG_TIMING_CTRL, 0x11);
	lt6911c_i2c_rd16(client, REG_HTOTAL_H, REG_HTOTAL_L, &htotal);
	lt6911c_i2c_rd16(client, REG_VTOTAL_H, REG_VTOTAL_L, &vtotal);
	lt6911c_i2c_rd16(client, REG_HACTIVE_H, REG_HACTIVE_L, &hactive);
	lt6911c_i2c_rd16(client, REG_VACTIVE_H, REG_VACTIVE_L, &vactive);

	/* Read audio status registers */
	lt6911c_i2c_rd(client, REG_AUDIO_PRESENT, &audio_pres);
	lt6911c_i2c_rd(client, REG_AUDIO_MUTE, &audio_mute);
	lt6911c_i2c_rd(client, REG_AUDIO_REAL, &audio_real);

	/* LT6911C reports horizontal counts in dual-pixel units */
	hactive *= 2;
	htotal *= 2;

	if (htotal > 0 && vtotal > 0 && pclk_khz > 0)
		fps = (pclk_khz * 1000U) / ((u32)htotal * (u32)vtotal);

	if (hactive == 0 || vactive == 0) {
		lt->signal_locked = false;
		lt->detected_width = 0;
		lt->detected_height = 0;
		lt->detected_fps = 0;
	} else if ((hactive % 4) != 0 || (vactive % 4) != 0) {
		dev_err(&client->dev,
			"%s: width and height must be divisible by 4\n",
			__func__);
		lt->signal_locked = false;
	} else {
		lt->signal_locked = true;
		lt->detected_width = hactive;
		lt->detected_height = vactive;
		lt->detected_fps = fps ? fps : 60;
		lt->htotal = htotal;
		lt->vtotal = vtotal;
		lt->cur_mode = lt6911c_match_mode(hactive, vactive);
	}

	lt->audio_present = (audio_pres != 0);
	lt->audio_mute = (audio_mute != 0);
	lt->audio_sampling_rate = audio_real ? 48000 : 0;

	dev_info(&client->dev,
		 "Resolution: %ux%u@%u fps (htotal=%u, vtotal=%u) audio: %d realaudio: %d\n",
		 lt->detected_width, lt->detected_height, lt->detected_fps,
		 lt->htotal, lt->vtotal, lt->audio_present, audio_real);

out_release:
	lt6911c_i2c_wr(client, REG_I2C_ENABLE, 0x00);
	return ret;
}

static void lt6911c_resolution_work_handler(struct work_struct *work)
{
	struct lt6911c *lt = container_of(to_delayed_work(work),
					  struct lt6911c, res_work);

	mutex_lock(&lt->mutex);
	lt6911c_get_timing(lt);
	mutex_unlock(&lt->mutex);
}

static irqreturn_t lt6911c_res_change_irq_handler(int irq, void *dev_id)
{
	struct lt6911c *lt = dev_id;

	schedule_delayed_work(&lt->res_work, msecs_to_jiffies(100));
	return IRQ_HANDLED;
}

/* --- Sysfs attributes (/sys/bus/i2c/devices/1-002b/*) --- */

static ssize_t show_firmware_version(struct device *dev,
				     struct device_attribute *attr, char *buf)
{
	struct lt6911c *lt = i2c_get_clientdata(to_i2c_client(dev));

	return sprintf(buf, "%x.%x.%x.%x.%x\n",
		       lt->fw_version[0], lt->fw_version[1],
		       lt->fw_version[2], lt->fw_version[3],
		       lt->fw_version[4]);
}

static ssize_t show_resolution_info(struct device *dev,
				    struct device_attribute *attr, char *buf)
{
	struct lt6911c *lt = i2c_get_clientdata(to_i2c_client(dev));

	if (!lt->signal_locked || lt->detected_width == 0 ||
	    lt->detected_height == 0)
		return sprintf(buf, "no signal\n");

	return sprintf(buf, "%ux%u@%u\n",
		       lt->detected_width, lt->detected_height,
		       lt->detected_fps);
}

static ssize_t show_hotplug_status(struct device *dev,
				   struct device_attribute *attr, char *buf)
{
	struct lt6911c *lt = i2c_get_clientdata(to_i2c_client(dev));
	int val;

	if (!lt->hotplug_gpio)
		return sprintf(buf, "error\n");
	val = gpiod_get_value_cansleep(lt->hotplug_gpio);
	return sprintf(buf, "%d\n", val);
}

static ssize_t show_audio_present(struct device *dev,
				  struct device_attribute *attr, char *buf)
{
	struct lt6911c *lt = i2c_get_clientdata(to_i2c_client(dev));

	return sprintf(buf, "%d\n", lt->audio_present ? 1 : 0);
}

static ssize_t show_audio_mute(struct device *dev,
			       struct device_attribute *attr, char *buf)
{
	struct lt6911c *lt = i2c_get_clientdata(to_i2c_client(dev));

	return sprintf(buf, "%d\n", lt->audio_mute ? 1 : 0);
}

static ssize_t show_audio_sampling_rate(struct device *dev,
					struct device_attribute *attr,
					char *buf)
{
	struct lt6911c *lt = i2c_get_clientdata(to_i2c_client(dev));

	return sprintf(buf, "%u\n", lt->audio_sampling_rate);
}

static ssize_t set_reset_status(struct device *dev,
				struct device_attribute *attr,
				const char *buf, size_t count)
{
	struct lt6911c *lt = i2c_get_clientdata(to_i2c_client(dev));
	int val = 0;

	if (kstrtoint(buf, 0, &val) == 0 && val) {
		mutex_lock(&lt->mutex);
		lt6911c_reset(lt);
		mutex_unlock(&lt->mutex);
	}
	return count;
}

static ssize_t set_conversion_gain_status(struct device *dev,
					  struct device_attribute *attr,
					  const char *buf, size_t count)
{
	struct lt6911c *lt = i2c_get_clientdata(to_i2c_client(dev));
	int val = 0;

	if (kstrtoint(buf, 0, &val) < 0 || (val != 0 && val != 1)) {
		dev_err(dev, "input 0 for LCG, 1 for HCG, cur %d\n",
			lt->conversion_gain);
		return -EINVAL;
	}
	lt->conversion_gain = val;
	return count;
}

static DEVICE_ATTR(version, 0444, show_firmware_version, NULL);
static DEVICE_ATTR(resolution, 0444, show_resolution_info, NULL);
static DEVICE_ATTR(hotplug_status, 0444, show_hotplug_status, NULL);
static DEVICE_ATTR(audio_present, 0444, show_audio_present, NULL);
static DEVICE_ATTR(audio_mute, 0444, show_audio_mute, NULL);
static DEVICE_ATTR(audio_sampling_rate, 0444, show_audio_sampling_rate, NULL);
static DEVICE_ATTR(reset, 0200, NULL, set_reset_status);
static DEVICE_ATTR(cam_s_cg, 0200, NULL, set_conversion_gain_status);

static struct device_attribute *const lt6911c_sysfs_attrs[] = {
	&dev_attr_version,
	&dev_attr_resolution,
	&dev_attr_hotplug_status,
	&dev_attr_audio_present,
	&dev_attr_audio_mute,
	&dev_attr_audio_sampling_rate,
	&dev_attr_reset,
	&dev_attr_cam_s_cg,
};

/* --- V4L2 Subdev Ops --- */

static int lt6911c_enum_mbus_code(struct v4l2_subdev *sd,
				  struct v4l2_subdev_pad_config *cfg,
				  struct v4l2_subdev_mbus_code_enum *code)
{
	if (code->index > 0)
		return -EINVAL;
	code->code = MEDIA_BUS_FMT_UYVY8_2X8;
	return 0;
}

static int lt6911c_enum_frame_sizes(struct v4l2_subdev *sd,
				    struct v4l2_subdev_pad_config *cfg,
				    struct v4l2_subdev_frame_size_enum *fse)
{
	if (fse->index >= ARRAY_SIZE(supported_modes))
		return -EINVAL;
	if (fse->code != MEDIA_BUS_FMT_UYVY8_2X8)
		return -EINVAL;

	fse->min_width  = supported_modes[fse->index].width;
	fse->max_width  = supported_modes[fse->index].width;
	fse->min_height = supported_modes[fse->index].height;
	fse->max_height = supported_modes[fse->index].height;
	return 0;
}

static int lt6911c_enum_frame_interval(struct v4l2_subdev *sd,
				       struct v4l2_subdev_pad_config *cfg,
				       struct v4l2_subdev_frame_interval_enum *fie)
{
	if (fie->index >= ARRAY_SIZE(supported_modes))
		return -EINVAL;
	fie->code = MEDIA_BUS_FMT_UYVY8_2X8;
	fie->width = supported_modes[fie->index].width;
	fie->height = supported_modes[fie->index].height;
	fie->interval = supported_modes[fie->index].max_fps;
	return 0;
}

static int lt6911c_get_fmt(struct v4l2_subdev *sd,
			   struct v4l2_subdev_pad_config *cfg,
			   struct v4l2_subdev_format *fmt)
{
	struct lt6911c *lt = to_lt6911c(sd);
	const struct lt6911c_mode *mode;

	mutex_lock(&lt->mutex);
	mode = lt->cur_mode ? lt->cur_mode : &supported_modes[2];
	fmt->format.width = lt->signal_locked ? lt->detected_width : mode->width;
	fmt->format.height = lt->signal_locked ? lt->detected_height : mode->height;
	fmt->format.code = MEDIA_BUS_FMT_UYVY8_2X8;
	fmt->format.field = V4L2_FIELD_NONE;
	mutex_unlock(&lt->mutex);
	return 0;
}

static int lt6911c_set_fmt(struct v4l2_subdev *sd,
			   struct v4l2_subdev_pad_config *cfg,
			   struct v4l2_subdev_format *fmt)
{
	struct lt6911c *lt = to_lt6911c(sd);
	const struct lt6911c_mode *mode;

	mutex_lock(&lt->mutex);
	mode = lt6911c_match_mode(fmt->format.width, fmt->format.height);
	lt->cur_mode = mode;
	fmt->format.width = mode->width;
	fmt->format.height = mode->height;
	fmt->format.code = MEDIA_BUS_FMT_UYVY8_2X8;
	fmt->format.field = V4L2_FIELD_NONE;
	mutex_unlock(&lt->mutex);
	return 0;
}

static int lt6911c_g_frame_interval(struct v4l2_subdev *sd,
				    struct v4l2_subdev_frame_interval *fi)
{
	struct lt6911c *lt = to_lt6911c(sd);

	mutex_lock(&lt->mutex);
	fi->interval = lt->cur_mode ? lt->cur_mode->max_fps :
				      supported_modes[2].max_fps;
	mutex_unlock(&lt->mutex);
	return 0;
}

static int lt6911c_g_mbus_config(struct v4l2_subdev *sd,
				 struct v4l2_mbus_config *config)
{
	config->type = V4L2_MBUS_CSI2;
	config->flags = V4L2_MBUS_CSI2_4_LANE | V4L2_MBUS_CSI2_CHANNEL_0 |
			V4L2_MBUS_CSI2_CONTINUOUS_CLOCK;
	return 0;
}

static int lt6911c_s_stream(struct v4l2_subdev *sd, int on)
{
	struct lt6911c *lt = to_lt6911c(sd);

	mutex_lock(&lt->mutex);
	lt->streaming = !!on;
	if (on)
		lt6911c_get_timing(lt);
	mutex_unlock(&lt->mutex);
	return 0;
}

static long lt6911c_ioctl(struct v4l2_subdev *sd, unsigned int cmd, void *arg)
{
	struct lt6911c *lt = to_lt6911c(sd);
	struct rkmodule_inf *inf;
	struct rkmodule_hdr_cfg *hdr;

	switch (cmd) {
	case RKMODULE_GET_MODULE_INFO:
		inf = (struct rkmodule_inf *)arg;
		memset(inf, 0, sizeof(*inf));
		strlcpy(inf->base.sensor, LT6911C_NAME,
			sizeof(inf->base.sensor));
		strlcpy(inf->base.module, lt->module_name ? lt->module_name : "",
			sizeof(inf->base.module));
		strlcpy(inf->base.lens, lt->len_name ? lt->len_name : "",
			sizeof(inf->base.lens));
		return 0;
	case RKMODULE_GET_HDR_CFG:
		hdr = (struct rkmodule_hdr_cfg *)arg;
		hdr->esp.mode = HDR_NORMAL_VC;
		hdr->hdr_mode = NO_HDR;
		return 0;
	default:
		return -ENOIOCTLCMD;
	}
}

static int lt6911c_s_power(struct v4l2_subdev *sd, int on)
{
	struct lt6911c *lt = to_lt6911c(sd);
	int ret = 0;

	mutex_lock(&lt->mutex);
	if (on && !lt->power_on) {
		ret = pm_runtime_get_sync(&lt->client->dev);
		if (ret >= 0) {
			lt->power_on = true;
			ret = 0;
		}
	} else if (!on && lt->power_on) {
		pm_runtime_put(&lt->client->dev);
		lt->power_on = false;
	}
	mutex_unlock(&lt->mutex);
	return ret;
}

static const struct v4l2_subdev_core_ops lt6911c_core_ops = {
	.s_power = lt6911c_s_power,
	.ioctl   = lt6911c_ioctl,
};

static const struct v4l2_subdev_video_ops lt6911c_video_ops = {
	.s_stream         = lt6911c_s_stream,
	.g_frame_interval = lt6911c_g_frame_interval,
	.g_mbus_config    = lt6911c_g_mbus_config,
};

static const struct v4l2_subdev_pad_ops lt6911c_pad_ops = {
	.enum_mbus_code      = lt6911c_enum_mbus_code,
	.enum_frame_size     = lt6911c_enum_frame_sizes,
	.enum_frame_interval = lt6911c_enum_frame_interval,
	.get_fmt             = lt6911c_get_fmt,
	.set_fmt             = lt6911c_set_fmt,
};

static const struct v4l2_subdev_ops lt6911c_subdev_ops = {
	.core  = &lt6911c_core_ops,
	.video = &lt6911c_video_ops,
	.pad   = &lt6911c_pad_ops,
};

static int lt6911c_check_chip_id(struct lt6911c *lt)
{
	struct i2c_client *client = lt->client;
	u16 id = 0;
	int ret;

	ret = lt6911c_i2c_wr(client, REG_I2C_ENABLE, 0x01);
	if (ret)
		return ret;

	ret = lt6911c_i2c_rd16(client, REG_CHIP_ID_H, REG_CHIP_ID_L, &id);
	lt6911c_i2c_wr(client, REG_I2C_ENABLE, 0x00);
	if (ret)
		return ret;

	if (id != LT6911C_CHIP_ID_EXPECTED) {
		dev_err(&client->dev, "chipid err, read:%#x, expect:%#x\n",
			id, LT6911C_CHIP_ID_EXPECTED);
		return -ENODEV;
	}

	dev_info(&client->dev, "check chipid ok, id:%#x\n", id);
	return 0;
}

static int lt6911c_probe(struct i2c_client *client,
			 const struct i2c_device_id *id)
{
	struct device *dev = &client->dev;
	struct device_node *node = dev->of_node;
	struct lt6911c *lt;
	unsigned int i;
	int ret;

	dev_info(dev, "driver version: %02x.%02x.%02x\n",
		 DRIVER_VERSION >> 16, (DRIVER_VERSION & 0xFF00) >> 8,
		 DRIVER_VERSION & 0xFF);

	lt = devm_kzalloc(dev, sizeof(*lt), GFP_KERNEL);
	if (!lt)
		return -ENOMEM;

	lt->client = client;
	lt->cur_mode = &supported_modes[2];
	mutex_init(&lt->mutex);
	INIT_DELAYED_WORK(&lt->res_work, lt6911c_resolution_work_handler);

	of_property_read_u32(node, RKMODULE_CAMERA_MODULE_INDEX,
			     &lt->module_index);
	of_property_read_string(node, RKMODULE_CAMERA_MODULE_FACING,
				&lt->module_facing);
	of_property_read_string(node, RKMODULE_CAMERA_MODULE_NAME,
				&lt->module_name);
	of_property_read_string(node, RKMODULE_CAMERA_LENS_NAME,
				&lt->len_name);

	lt->xvclk = devm_clk_get(dev, "xvclk");
	if (IS_ERR(lt->xvclk))
		dev_warn(dev, "Failed to get xvclk\n");

	lt->reset_gpio = devm_gpiod_get_optional(dev, "reset", GPIOD_OUT_LOW);
	lt->pwdn_gpio = devm_gpiod_get_optional(dev, "pwdn", GPIOD_OUT_LOW);
	lt->res_gpio = devm_gpiod_get_optional(dev, "resolution", GPIOD_IN);
	lt->hotplug_gpio = devm_gpiod_get_optional(dev, "hotplug", GPIOD_IN);

	for (i = 0; i < LT6911C_NUM_SUPPLIES; i++)
		lt->supplies[i].supply = lt6911c_supply_names[i];
	ret = devm_regulator_bulk_get(dev, LT6911C_NUM_SUPPLIES, lt->supplies);
	if (ret)
		dev_warn(dev, "Failed to get power regulators\n");

	lt->pinctrl = devm_pinctrl_get(dev);
	if (!IS_ERR(lt->pinctrl)) {
		lt->pins_default = pinctrl_lookup_state(lt->pinctrl,
							"rockchip,camera_default");
		lt->pins_sleep = pinctrl_lookup_state(lt->pinctrl,
						      "rockchip,camera_sleep");
		if (!IS_ERR_OR_NULL(lt->pins_default))
			pinctrl_select_state(lt->pinctrl, lt->pins_default);
	}

	lt6911c_reset(lt);

	ret = lt6911c_check_chip_id(lt);
	if (ret)
		return ret;

	v4l2_i2c_subdev_init(&lt->subdev, client, &lt6911c_subdev_ops);
	v4l2_ctrl_handler_init(&lt->ctrl_handler, 2);
	lt->link_freq = v4l2_ctrl_new_int_menu(&lt->ctrl_handler, NULL,
					       V4L2_CID_LINK_FREQ, 0, 0,
					       lt6911c_link_freq_items);
	lt->pixel_rate = v4l2_ctrl_new_std(&lt->ctrl_handler, NULL,
					   V4L2_CID_PIXEL_RATE, 0,
					   LT6911C_PIXEL_RATE, 1,
					   LT6911C_PIXEL_RATE);
	if (lt->ctrl_handler.error) {
		ret = lt->ctrl_handler.error;
		dev_err(dev, "Failed to init controls(%d)\n", ret);
		goto err_free_handler;
	}
	lt->subdev.ctrl_handler = &lt->ctrl_handler;

	lt->pad.flags = MEDIA_PAD_FL_SOURCE;
	lt->subdev.entity.function = MEDIA_ENT_F_CAM_SENSOR;
	ret = media_entity_pads_init(&lt->subdev.entity, 1, &lt->pad);
	if (ret)
		goto err_free_handler;

	snprintf(lt->subdev.name, sizeof(lt->subdev.name), "m%02u_%s_%s %s",
		 lt->module_index,
		 (lt->module_facing && !strcmp(lt->module_facing, "back")) ?
			"b" : "f",
		 LT6911C_NAME, dev_name(dev));

	ret = v4l2_async_register_subdev_sensor_common(&lt->subdev);
	if (ret) {
		dev_err(dev, "v4l2 async register subdev failed\n");
		goto err_clean_entity;
	}

	for (i = 0; i < ARRAY_SIZE(lt6911c_sysfs_attrs); i++) {
		if (device_create_file(dev, lt6911c_sysfs_attrs[i]))
			dev_warn(dev, "failed to create sysfs interface %s\n",
				 lt6911c_sysfs_attrs[i]->attr.name);
	}

	if (!IS_ERR_OR_NULL(lt->res_gpio)) {
		lt->res_irq = gpiod_to_irq(lt->res_gpio);
		if (lt->res_irq >= 0) {
			ret = devm_request_threaded_irq(
				dev, lt->res_irq, NULL,
				lt6911c_res_change_irq_handler,
				IRQF_TRIGGER_RISING | IRQF_TRIGGER_FALLING |
				IRQF_ONESHOT,
				"lt6911c_res_change", lt);
			if (ret)
				dev_warn(dev,
					 "Failed to request resolution change IRQ\n");
		}
	}

	pm_runtime_set_active(dev);
	pm_runtime_enable(dev);
	pm_runtime_idle(dev);

	lt6911c_get_timing(lt);
	return 0;

err_clean_entity:
	media_entity_cleanup(&lt->subdev.entity);
err_free_handler:
	v4l2_ctrl_handler_free(&lt->ctrl_handler);
	return ret;
}

static int lt6911c_remove(struct i2c_client *client)
{
	struct lt6911c *lt = i2c_get_clientdata(client);
	unsigned int i;

	for (i = 0; i < ARRAY_SIZE(lt6911c_sysfs_attrs); i++)
		device_remove_file(&client->dev, lt6911c_sysfs_attrs[i]);

	cancel_delayed_work_sync(&lt->res_work);
	v4l2_async_unregister_subdev(&lt->subdev);
	media_entity_cleanup(&lt->subdev.entity);
	v4l2_ctrl_handler_free(&lt->ctrl_handler);
	pm_runtime_disable(&client->dev);
	pm_runtime_set_suspended(&client->dev);
	return 0;
}

static const struct of_device_id lt6911c_of_match[] = {
	{ .compatible = "lontium, lt6911" },
	{ /* sentinel */ }
};
MODULE_DEVICE_TABLE(of, lt6911c_of_match);

static const struct i2c_device_id lt6911c_id[] = {
	{ LT6911C_NAME, 0 },
	{ /* sentinel */ }
};
MODULE_DEVICE_TABLE(i2c, lt6911c_id);

static struct i2c_driver lt6911c_i2c_driver = {
	.driver = {
		.name           = LT6911C_NAME,
		.of_match_table = lt6911c_of_match,
	},
	.probe    = lt6911c_probe,
	.remove   = lt6911c_remove,
	.id_table = lt6911c_id,
};

module_i2c_driver(lt6911c_i2c_driver);

MODULE_LICENSE("GPL v2");
MODULE_DESCRIPTION("Clean-room Lontium LT6911C HDMI-to-MIPI-CSI2 driver");
